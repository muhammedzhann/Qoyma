import os
import re
import secrets
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal

import mysql.connector
from flask import Flask, flash, g, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

UNITS = ("дана", "кг", "л", "қаптама", "жинақ")
HISTORY = {
    "arrivals": ("arrival_date", "Тауар кірісі"),
    "sales": ("sale_date", "Тауар сату"),
}
CATEGORY_SUGGESTIONS = (
    "Нан және тоқаш", "Көкөністер", "Жемістер", "Жидектер", "Ет өнімдері",
    "Құс еті", "Балық және теңіз өнімдері", "Шұжық өнімдері", "Жұмыртқа",
    "Жарма және бұршақ", "Ұн және пісіру өнімдері", "Макарон өнімдері",
    "Өсімдік майлары", "Дәмдеуіштер", "Тұздықтар", "Консервілер",
    "Тұздалған өнімдер", "Кептірілген жемістер", "Жаңғақтар мен дәндер",
    "Шай және кофе", "Шырындар", "Ауыз су", "Газдалған сусындар", "Тәттілер",
    "Печенье және вафли", "Дайын тағамдар", "Мұздатылған өнімдер", "Балмұздақ",
    "Балалар тағамы", "Үй жануарларына арналған тауарлар", "Асүй керек-жарақтары",
    "Бір реттік ыдыстар", "Ыдыс жуу құралдары", "Кір жуу құралдары",
    "Үй тазалау құралдары", "Қағаз өнімдері", "Балалар күтімі",
    "Ауыз қуысының күтімі", "Шаш күтімі", "Дене күтімі",
)
DIRECTORIES = {
    "categories": ("Санаттар", (("name", "Санат атауы", 100),)),
    "suppliers": ("Жеткізушілер", (
        ("name", "Компания атауы", 150), ("phone", "Телефон", 30),
        ("address", "Мекенжай", 255),
    )),
}


# Сұраныс кезінде жергілікті деректер қорына қосыламыз.
def get_db_connection():
    if "db" not in g:
        g.db = mysql.connector.connect(
            host="localhost", user="root", password="", database="shop_inventory", port=3306,
            charset="utf8mb4", autocommit=True,
        )
    return g.db


@app.teardown_appcontext
def close_db(error):
    # Сұраныс аяқталғанда қосылымды жабамыз.
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction():
    # Барлық жазу сұраныстарын бір транзакцияда орындаймыз.
    db = get_db_connection()
    db.start_transaction()
    cursor = db.cursor(dictionary=True, buffered=True)
    try:
        yield cursor
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        cursor.close()


# Параметрлері бар SELECT нәтижесін қайтарамыз.
def query(sql, params=()):
    with get_db_connection().cursor(dictionary=True, buffered=True) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def write(sql, params):
    # Бір жазу сұранысын транзакция арқылы орындаймыз.
    with transaction() as cursor:
        cursor.execute(sql, params)


@app.errorhandler(mysql.connector.Error)
def database_error(error):
    # Сервердің техникалық мәліметтерін журналға жазамыз.
    app.logger.error("Database error: %s", error)
    return render_template("base.html", page_error=(
        "Деректер қорымен жұмыс істеу мүмкін болмады. MySQL қызметін және database.sql импортының нәтижесін тексеріңіз."
    )), 503


@app.before_request
def require_login():
    # Ішкі беттерге тек жүйеге кірген пайдаланушы өтеді.
    if request.endpoint not in (None, "login", "static") and "user_id" not in session:
        return redirect(url_for("login"))


@app.template_filter("money")
def money(value):
    # Ақша мәндерін теңгемен көрсетеміз.
    return f"{value:,.2f}".replace(",", " ") + " ₸"


def required(field, label, limit):
    # Мәтіннің бос еместігін және ұзындығын тексереміз.
    value = request.form.get(field, "").strip()
    if not value or len(value) > limit:
        raise ValueError(f"«{label}» өрісіне 1–{limit} таңба енгізіңіз.")
    return value


def integer(field, label, minimum=1):
    # Сандар INT бағанының ауқымында болуы керек.
    raw = request.form.get(field, "").strip()
    try:
        if re.fullmatch(r"[0-9]+", raw):
            value = int(raw)
            if minimum <= value <= 2147483647:
                return value
    except ValueError:
        pass
    raise ValueError(f"«{label}» өрісіне {minimum} мен 2 147 483 647 арасындағы бүтін сан енгізіңіз.")


def price(field, label):
    # Бағаның дәлдігін DECIMAL арқылы сақтаймыз.
    raw = request.form.get(field, "").strip()
    if re.fullmatch(r"[0-9]+(?:[.,][0-9]{1,2})?", raw):
        value = Decimal(raw.replace(",", "."))
        if value <= Decimal("9999999999.99"):
            return value
    raise ValueError(f"«{label}» өрісіне 0–9 999 999 999,99 аралығында, екі ондық таңбаға дейінгі баға енгізіңіз.")


def date_range(default_start="", default_end=""):
    # Күндер бос болуы мүмкін, бірақ берілген аралық дұрыс болуы керек.
    start = request.args.get("start", default_start)
    end = request.args.get("end", default_end)
    try:
        parsed_start = date.fromisoformat(start) if start else None
        parsed_end = date.fromisoformat(end) if end else None
        for raw, parsed in ((start, parsed_start), (end, parsed_end)):
            if parsed and (parsed.isoformat() != raw or parsed.year < 1000 or parsed == date.max):
                raise ValueError
        if parsed_start and parsed_end and parsed_start > parsed_end:
            raise ValueError
    except ValueError:
        flash("Күн аралығы дұрыс енгізілмеді.", "error")
        return start, end, False
    return start, end, True


def date_conditions(column, start, end):
    # Соңғы күнді толығымен қамту үшін келесі күннің басын аламыз.
    conditions, params = [], []
    if start:
        conditions.append(f"{column} >= %s")
        params.append(start)
    if end:
        conditions.append(f"{column} < %s")
        params.append(date.fromisoformat(end) + timedelta(days=1))
    return (" WHERE " + " AND ".join(conditions) if conditions else ""), params


@app.route("/login", methods=["GET", "POST"])
def login():
    # Логин мен парольді деректер қорынан тексереміз.
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if username and password and len(username) <= 50 and len(password) <= 100:
            users = query("SELECT id, full_name, password FROM users WHERE username = %s", (username,))
            if users and users[0]["password"] == password:
                session.clear()
                session.update(user_id=users[0]["id"], full_name=users[0]["full_name"])
                return redirect(url_for("dashboard"))
        flash("Логин немесе пароль қате.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["GET", "POST"])
def logout():
    # Растау терезесінен кейін сеансты аяқтаймыз.
    if request.method == "GET":
        return dashboard(confirm_logout=True)
    session.clear()
    return redirect(url_for("login"))


def operation_history(kind, where="", params=(), recent=False):
    # Операция жазбаларына тауар мен жеткізуші атауын қосамыз.
    column, _ = HISTORY[kind]
    supplier_field, supplier_join = "", ""
    if kind == "arrivals":
        supplier_field = ", s.name AS supplier_name"
        supplier_join = " INNER JOIN suppliers s ON s.id = h.supplier_id"
    limit = " LIMIT 5" if recent else ""
    return query(
        f"SELECT h.*, h.{column} AS operation_date, p.name AS product_name{supplier_field} "
        f"FROM {kind} h INNER JOIN products p ON p.id = h.product_id{supplier_join}"
        f"{where} ORDER BY h.{column} DESC, h.id DESC{limit}", params,
    )


@app.route("/")
@app.route("/dashboard")
def dashboard(confirm_logout=False):
    # Қойма көрсеткіштері мен соңғы операцияларды шығарамыз.
    stock = query("""
        SELECT COUNT(*) AS product_count, COALESCE(SUM(quantity), 0) AS units,
               COALESCE(SUM(stock_value), 0) AS stock_value,
               COUNT(CASE WHEN quantity <= min_quantity THEN 1 END) AS low_count,
               (SELECT COUNT(*) FROM categories) AS category_count,
               (SELECT COUNT(*) FROM suppliers) AS supplier_count
        FROM warehouse_view
    """)[0]
    today = query("""
        SELECT COALESCE(SUM(total), 0) AS revenue, COALESCE(SUM(quantity), 0) AS sold
        FROM sales WHERE sale_date >= CURRENT_DATE AND sale_date < CURRENT_DATE + INTERVAL 1 DAY
    """)[0]
    return render_template("dashboard.html", stock=stock, today=today,
                           confirm_logout=confirm_logout, modal_open=confirm_logout,
                           arrivals=operation_history("arrivals", recent=True),
                           sales=operation_history("sales", recent=True))


@app.get("/products")
def products():
    return render_products()


def render_products(product=None, original=None, deletion=None, details=None):
    # Атауы, штрихкоды және санаты бойынша сүземіз.
    term = request.args.get("q", "").strip()
    category = request.args.get("category", type=int)
    barcode = request.args.get("barcode", "").strip()
    escaped = term.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    rows = query("""
        SELECT p.*, c.name AS category_name
        FROM products p INNER JOIN categories c ON c.id = p.category_id
        WHERE (p.name LIKE %s ESCAPE '!' OR p.barcode LIKE %s ESCAPE '!')
          AND (%s IS NULL OR p.category_id = %s)
          AND (%s IS NULL OR p.barcode = %s)
        ORDER BY p.name, p.id
    """, (f"%{escaped}%", f"%{escaped}%", category, category, barcode or None, barcode))
    modal_open = product is not None or deletion is not None or details is not None
    filter_open = "filter" in request.args and not modal_open
    modal_open = modal_open or filter_open
    template = "products.html"
    if product is not None:
        template = "product_edit.html" if original else "product_add.html"
    catalog = []
    if product is not None and not original:
        catalog = query("""
            SELECT id, name, barcode, category_id, purchase_price, sale_price, min_quantity, unit
            FROM products ORDER BY name, barcode
        """)
        for item in catalog:
            item["edit_url"] = url_for("product_form", id=item["id"])
    name_suggestions = list(dict.fromkeys(item["name"] for item in catalog if valid_product_name(item["name"])))
    return render_template(
        template,
        rows=rows, term=term, category=category, barcode=barcode, product=product,
        name_suggestions=name_suggestions, catalog=catalog,
        barcodes=query("SELECT barcode, name FROM products ORDER BY barcode") if filter_open else [],
        units=UNITS, modal_open=modal_open, filter_open=filter_open, deletion=deletion,
        original=original or {}, details=details,
        categories=query("SELECT * FROM categories ORDER BY name"),
    )


@app.get("/products/<int:id>")
def product_details(id):
    # Тауардың қоймадағы деректерін және оған байланысты операцияларды көрсетеміз.
    rows = query("SELECT * FROM warehouse_view WHERE id = %s", (id,))
    if not rows:
        flash("Тауар табылмады.", "error")
        return redirect(url_for("products"))
    arrivals = operation_history("arrivals", " WHERE h.product_id = %s", (id,))
    sales = operation_history("sales", " WHERE h.product_id = %s", (id,))
    suppliers = query("""
        SELECT DISTINCT s.id, s.name, s.phone, s.address
        FROM suppliers s INNER JOIN arrivals a ON a.supplier_id = s.id
        WHERE a.product_id = %s ORDER BY s.name, s.id
    """, (id,))
    return render_products(details={
        "product": rows[0], "arrivals": arrivals, "sales": sales, "suppliers": suppliers,
        "arrived": sum(row["quantity"] for row in arrivals),
        "sold": sum(row["quantity"] for row in sales),
    })


def valid_product_name(name):
    # Тауар атауына әріптер мен бос орын ғана енгізіледі.
    return bool(name.strip()) and all(char.isalpha() or char == " " for char in name)


@app.route("/products/add", methods=["GET", "POST"])
@app.route("/products/edit/<int:id>", methods=["GET", "POST"])
def product_form(id=None):
    # Тауар мәліметтерін сақтаймыз. Қалдықты триггерлер өзгертеді.
    original = {}
    product = {}
    has_arrivals = False
    if id is not None:
        rows = query("""
            SELECT p.*, EXISTS(SELECT 1 FROM arrivals WHERE product_id = p.id) AS has_arrivals
            FROM products p WHERE p.id = %s
        """, (id,))
        if not rows:
            flash("Тауар табылмады.", "error")
            return redirect(url_for("products"))
        original = rows[0]
        product = original
        has_arrivals = bool(original["has_arrivals"])
    if request.method == "POST":
        product = request.form.to_dict()
        if has_arrivals:
            product["purchase_price"] = original["purchase_price"]
        try:
            name = required("name", "Тауар атауы", 150)
            category = integer("category_id", "Санат")
            barcode = required("barcode", "Штрихкод", 50)
            if name != original.get("name") and not valid_product_name(name):
                raise ValueError("Тауар атауына тек әріптер мен бос орын енгізіңіз.")
            if barcode != original.get("barcode") and not re.fullmatch(r"[0-9]+", barcode):
                raise ValueError("Штрихкодқа тек цифр енгізіңіз.")
            if has_arrivals:
                purchase = product["purchase_price"]
            else:
                raw_purchase = request.form.get("purchase_price", "").strip()
                unchanged = original and raw_purchase == str(original["purchase_price"])
                if not unchanged and not re.fullmatch(r"[0-9]{1,10}", raw_purchase):
                    raise ValueError("Сатып алу бағасына 1–10 цифр енгізіңіз.")
                purchase = price("purchase_price", "Сатып алу бағасы")
            selling = price("sale_price", "Сату бағасы")
            minimum = integer("min_quantity", "Минималды қалдық", 0)
            unit = request.form.get("unit")
            if unit not in UNITS:
                raise ValueError("Өлшем бірлігін таңдаңыз.")
            params = (name, category, barcode, purchase, selling, minimum, unit)
            if id is None:
                write("""
                    INSERT INTO products (name, category_id, barcode, purchase_price, sale_price, min_quantity, unit)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """, params)
            else:
                write("""
                    UPDATE products SET name = %s, category_id = %s, barcode = %s,
                    purchase_price = CASE
                        WHEN EXISTS (SELECT 1 FROM arrivals WHERE product_id = %s) THEN purchase_price
                        ELSE %s
                    END,
                    sale_price = %s, min_quantity = %s, unit = %s
                    WHERE id = %s
                """, (name, category, barcode, id, purchase, selling, minimum, unit, id))
            flash("Тауар сақталды.", "success")
            if id is not None:
                return redirect(url_for("products", q=request.args.get("q"),
                                        category=request.args.get("category", type=int), barcode=request.args.get("barcode")))
            return redirect(url_for("products"))
        except ValueError as error:
            flash(str(error), "error")
        except mysql.connector.IntegrityError as error:
            messages = {1062: "Бұл штрихкод бұрын тіркелген.", 1452: "Таңдалған санат табылмады."}
            if error.errno not in messages:
                raise
            flash(messages[error.errno], "error")
    return render_products(product, original)


# Сыртқы кілттерге байланысты жазбаларды жоюға тыйым саламыз.
def delete_record(table, id):
    try:
        with transaction() as cursor:
            cursor.execute(f"DELETE FROM {table} WHERE id = %s", (id,))
            deleted = cursor.rowcount
        flash("Жазба жойылды." if deleted else "Жазба табылмады.", "success" if deleted else "error")
    except mysql.connector.IntegrityError as error:
        if error.errno != 1451:
            raise
        flash("Бұл жазбамен байланысқан деректер бар. Жою мүмкін емес.", "error")


@app.route("/products/delete/<int:id>", methods=["GET", "POST"])
def product_delete(id):
    # Тарихы жоқ тауарды жоямыз.
    if request.method == "GET":
        rows = query("SELECT name FROM products WHERE id = %s", (id,))
        if rows:
            return render_products(deletion=rows[0]["name"])
        flash("Тауар табылмады.", "error")
    else:
        delete_record("products", id)
    return redirect(url_for("products", q=request.args.get("q"), category=request.args.get("category", type=int), barcode=request.args.get("barcode")))


@app.get("/categories", defaults={"table": "categories"})
@app.get("/suppliers", defaults={"table": "suppliers"})
def directory(table, record=None, editing=False, deletion=None):
    # Санаттар мен жеткізушілер бірдей үлгімен көрсетіледі.
    title, fields = DIRECTORIES[table]
    if table == "categories":
        rows = query("""
            SELECT c.id, c.name, COUNT(p.id) AS product_count
            FROM categories c LEFT JOIN products p ON p.category_id = c.id
            GROUP BY c.id, c.name ORDER BY c.name, c.id
        """)
    else:
        rows = query("SELECT * FROM suppliers ORDER BY name, id")
    suggestions = []
    if table == "categories":
        existing = {row["name"].casefold() for row in rows}
        suggestions = [name for name in CATEGORY_SUGGESTIONS if name.casefold() not in existing]
    return render_template(f"{table}.html", table=table, title=title, fields=fields,
                           record=record, editing=editing, deletion=deletion,
                           modal_open=record is not None or deletion is not None,
                           rows=rows, suggestions=suggestions)


@app.route("/categories/add", methods=["GET", "POST"], defaults={"table": "categories"})
@app.route("/categories/edit/<int:id>", methods=["GET", "POST"], defaults={"table": "categories"})
@app.route("/suppliers/add", methods=["GET", "POST"], defaults={"table": "suppliers"})
@app.route("/suppliers/edit/<int:id>", methods=["GET", "POST"], defaults={"table": "suppliers"})
def directory_save(table, id=None):
    # Анықтамалықтың тек рұқсат етілген өрістерін қолданамыз.
    _, fields = DIRECTORIES[table]
    record = {}
    if id is not None:
        rows = query(f"SELECT * FROM {table} WHERE id = %s", (id,))
        if not rows:
            flash("Жазба табылмады.", "error")
            return redirect(url_for("directory", table=table))
        record = rows[0]
        if table == "suppliers":
            record["phone"] = re.sub(r"[^0-9]", "", record["phone"])
    if request.method == "GET":
        suggestion = request.args.get("suggestion")
        if table == "categories" and id is None and suggestion in CATEGORY_SUGGESTIONS:
            record["suggestion"] = suggestion
        return directory(table, record, editing=id is not None)
    try:
        suggestion = request.form.get("suggestion")
        company_choice = request.form.get("company_choice")
        if table == "categories" and id is None and suggestion in CATEGORY_SUGGESTIONS:
            values = (suggestion,)
        elif table == "suppliers" and id is None and company_choice not in (None, "", "custom"):
            company_id = integer("company_choice", "Компания атауы")
            companies = query("SELECT name FROM suppliers WHERE id = %s", (company_id,))
            if not companies:
                raise ValueError("Таңдалған компания табылмады.")
            values = (companies[0]["name"], required("phone", "Телефон", 30),
                      required("address", "Мекенжай", 255))
        else:
            values = tuple(required(field, label, limit) for field, label, limit in fields)
        if table == "suppliers" and not re.fullmatch(r"[0-9]+", values[1]):
            raise ValueError("Телефон нөміріне тек цифр енгізіңіз.")
        if id is None:
            columns = ", ".join(field for field, _, _ in fields)
            markers = ", ".join("%s" for _ in fields)
            write(f"INSERT INTO {table} ({columns}) VALUES ({markers})", values)
        else:
            assignments = ", ".join(f"{field} = %s" for field, _, _ in fields)
            write(f"UPDATE {table} SET {assignments} WHERE id = %s", (*values, id))
        flash("Жазба сақталды.", "success")
        return redirect(url_for("directory", table=table))
    except ValueError as error:
        flash(str(error), "error")
    except mysql.connector.IntegrityError as error:
        if error.errno != 1062:
            raise
        flash("Бұл санат бұрын тіркелген.", "error")
    return directory(table, request.form, editing=id is not None)


@app.route("/categories/delete/<int:id>", methods=["GET", "POST"], defaults={"table": "categories"})
@app.route("/suppliers/delete/<int:id>", methods=["GET", "POST"], defaults={"table": "suppliers"})
def directory_delete(table, id):
    # Тарихпен байланысы жоқ анықтамалық жазбасын жоямыз.
    if request.method == "GET":
        rows = query(f"SELECT name FROM {table} WHERE id = %s", (id,))
        if rows:
            return directory(table, deletion=rows[0]["name"])
        flash("Жазба табылмады.", "error")
    else:
        delete_record(table, id)
    return redirect(url_for("directory", table=table))


@app.get("/arrivals", defaults={"kind": "arrivals"})
@app.get("/sales", defaults={"kind": "sales"})
def history(kind, form_template=None, **form_data):
    # Кіріс пен сату тарихын операция күні бойынша сүземіз.
    start, end, valid = date_range()
    column, title = HISTORY[kind]
    where, params = date_conditions(f"h.{column}", start, end) if valid else ("", ())
    rows = operation_history(kind, where, params) if valid else []
    filter_open = form_template is None and ("filter" in request.args or not valid)
    return render_template(form_template or f"{kind}.html", rows=rows, kind=kind, title=title,
                           start=start, end=end, valid_dates=valid, modal_open=form_template is not None or filter_open,
                           filter_open=filter_open, **form_data)


def operation_total(quantity, unit_price):
    # Жалпы сома DECIMAL(14,2) шегінен аспауы керек.
    total = quantity * unit_price
    if total > Decimal("999999999999.99"):
        raise ValueError("Операция сомасы рұқсат етілген шектен асты.")
    return total


@app.route("/arrivals/add", methods=["GET", "POST"])
def arrival_add():
    # Кіріс жазбасы мен триггер өзгерісі бірге сақталады.
    if request.method == "POST":
        try:
            product = integer("product_id", "Тауар")
            supplier = integer("supplier_id", "Жеткізуші")
            quantity = integer("quantity", "Саны")
            unit_price = price("price", "Бірлік бағасы")
            total = operation_total(quantity, unit_price)
            with transaction() as cursor:
                cursor.execute("SELECT quantity FROM products WHERE id = %s FOR UPDATE", (product,))
                row = cursor.fetchone()
                if not row:
                    raise ValueError("Таңдалған тауар табылмады.")
                if row["quantity"] + quantity > 2147483647:
                    raise ValueError("Қоймадағы қалдық рұқсат етілген шектен асты.")
                cursor.execute("""
                    INSERT INTO arrivals (product_id, supplier_id, quantity, price, total)
                    VALUES (%s, %s, %s, %s, %s)
                """, (product, supplier, quantity, unit_price, total))
            flash("Тауар кірісі тіркелді.", "success")
            return redirect(url_for("history", kind="arrivals"))
        except ValueError as error:
            flash(str(error), "error")
        except mysql.connector.IntegrityError as error:
            if error.errno != 1452:
                raise
            flash("Таңдалған жеткізуші табылмады.", "error")
    return history("arrivals", "arrival_add.html", products=query("SELECT * FROM products ORDER BY name"),
                           suppliers=query("SELECT * FROM suppliers ORDER BY name"))


@app.route("/sales/add", methods=["GET", "POST"])
def sale_add():
    # Тауар жолын құлыптап, баға мен қалдықты бір транзакцияда оқимыз.
    if request.method == "POST":
        try:
            product = integer("product_id", "Тауар")
            quantity = integer("quantity", "Саны")
            with transaction() as cursor:
                cursor.execute("""
                    SELECT quantity, sale_price, purchase_price FROM products
                    WHERE id = %s FOR UPDATE
                """, (product,))
                row = cursor.fetchone()
                if not row:
                    raise ValueError("Таңдалған тауар табылмады.")
                if row["quantity"] < quantity:
                    raise ValueError("Қоймада жеткілікті тауар жоқ")
                total = operation_total(quantity, row["sale_price"])
                cursor.execute("""
                    INSERT INTO sales (product_id, quantity, price, cost_price, total)
                    VALUES (%s, %s, %s, %s, %s)
                """, (product, quantity, row["sale_price"], row["purchase_price"], total))
            flash("Сату операциясы тіркелді.", "success")
            return redirect(url_for("history", kind="sales"))
        except ValueError as error:
            flash(str(error), "error")
    return history("sales", "sale_add.html", products=query("SELECT * FROM products ORDER BY name"))


@app.get("/warehouse")
def warehouse():
    # Қойма кестесін SQL көрінісінен оқимыз.
    return render_template("warehouse.html", rows=query("SELECT * FROM warehouse_view ORDER BY name"))


@app.get("/reports")
def reports():
    # Айналым есептері кезеңге, қойма есебі ағымдағы қалдыққа негізделеді.
    today = query("SELECT CURRENT_DATE AS today")[0]["today"]
    start, end, valid = date_range(today.replace(day=1).isoformat(), today.isoformat())
    report, arrivals, best, statistics = None, None, None, None
    if valid:
        try:
            with get_db_connection().cursor(dictionary=True, buffered=True) as cursor:
                cursor.execute("CALL GetSalesReport(%s, %s)", (start or None, end or None))
                report = cursor.fetchone()
                while cursor.nextset():
                    pass
        except mysql.connector.ProgrammingError as error:
            if error.errno != 1305:
                raise
            where, params = date_conditions("sale_date", start, end)
            report = query("""
                SELECT COALESCE(SUM(quantity), 0) AS sold_quantity,
                        COALESCE(SUM(total), 0) AS revenue,
                       COALESCE(SUM(quantity * cost_price), 0) AS cost,
                       COALESCE(SUM(total - quantity * cost_price), 0) AS profit
                FROM sales
            """ + where, params)[0]
        where, params = date_conditions("arrival_date", start, end)
        arrivals = query("SELECT COALESCE(SUM(total), 0) AS total FROM arrivals" + where, params)[0]
        where, params = date_conditions("s.sale_date", start, end)
        best = query("""
            SELECT p.name, SUM(s.quantity) AS units FROM sales s
            INNER JOIN products p ON p.id = s.product_id
        """ + where + " GROUP BY p.id, p.name ORDER BY units DESC, p.id LIMIT 1", params)
        statistics = query("""
            SELECT AVG(s.price) AS average, MIN(s.price) AS minimum, MAX(s.price) AS maximum
            FROM sales s
        """ + where, params)[0]
    stock = query("SELECT COALESCE(SUM(stock_value), 0) AS total FROM warehouse_view")[0]
    low = query("SELECT * FROM warehouse_view WHERE quantity <= min_quantity ORDER BY quantity, name")
    filter_open = "filter" in request.args or not valid
    return render_template("reports.html", start=start, end=end, report=report, arrivals=arrivals,
                        filter_open=filter_open, modal_open=filter_open,
                        best=best, stock=stock, low=low, statistics=statistics)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
