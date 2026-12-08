const productForm = document.querySelector("#product-form");
const fields = productForm.querySelectorAll("input[required], select[required]");
const catalogData = document.getElementById("product-catalog");
const catalog = catalogData ? JSON.parse(catalogData.textContent) : [];
const productsByBarcode = new Map(catalog.map((product) => [product.barcode, product]));
const previousValues = new WeakMap();

function validationMessage(field) {
    const value = field.value.trim();
    const digits = /^[0-9]+$/;
    if (!value) {
        return field.tagName === "SELECT" ? "Мәнді таңдаңыз." : "Бұл өрісті толтырыңыз.";
    }
    if (field.name === "name" && value !== field.dataset.original && !/^[\p{L} ]+$/u.test(value)) {
        return "Тауар атауына тек әріптер мен бос орын енгізіңіз.";
    }
    if (field.name === "barcode" && value !== field.dataset.original && !digits.test(value)) {
        return "Штрихкодқа тек цифр енгізіңіз.";
    }
    if (field.name === "barcode" && productsByBarcode.has(value)) {
        return "Бұл штрихкод бұрын тіркелген.";
    }
    if (field.name === "min_quantity" && (!digits.test(value) || Number(value) > 2147483647)) {
        return "0 мен 2 147 483 647 арасындағы бүтін сан енгізіңіз.";
    }
    if (field.name === "purchase_price" && value !== field.dataset.original && !/^[0-9]{1,10}$/.test(value)) {
        return "Сатып алу бағасына 1–10 цифр енгізіңіз.";
    }
    if (field.name === "sale_price") {
        if (!/^[0-9]+(?:[.,][0-9]{1,2})?$/.test(value) || Number(value.replace(",", ".")) > 9999999999.99) {
            return "0–9 999 999 999,99 аралығында, екі ондық таңбаға дейінгі баға енгізіңіз.";
        }
    }
    if (field.maxLength > 0 && value !== field.dataset.original && [...value].length > field.maxLength) {
        return `Ең көбі ${field.maxLength} таңба енгізіңіз.`;
    }
    return "";
}

function validate(field) {
    const message = validationMessage(field);
    const error = document.getElementById(`${field.name}-error`);
    error.textContent = message;
    error.hidden = !message;
    field.setAttribute("aria-invalid", String(Boolean(message)));
    return !message;
}

for (const field of fields) {
    const error = document.createElement("small");
    error.id = `${field.name}-error`;
    error.className = "field-error";
    error.hidden = true;
    error.setAttribute("aria-live", "polite");
    (field.closest(".barcode-control") || field).after(error);
    const description = field.getAttribute("aria-describedby");
    field.setAttribute("aria-describedby", description ? `${description} ${error.id}` : error.id);
    previousValues.set(field, field.value);
    const digitsOnly = ["barcode", "purchase_price", "min_quantity"].includes(field.name);
    field.addEventListener("input", () => {
        if (digitsOnly && /[^0-9]/.test(field.value)) {
            field.value = previousValues.get(field);
            error.textContent = "Тек цифр енгізіңіз.";
            error.hidden = false;
            field.setAttribute("aria-invalid", "true");
            return;
        }
        previousValues.set(field, field.value);
        validate(field);
    });
    field.addEventListener("blur", () => validate(field));
}

const barcodeField = productForm.elements.namedItem("barcode");
const clearBarcode = document.getElementById("clear-product-barcode");
clearBarcode.hidden = false;
clearBarcode.addEventListener("click", () => {
    barcodeField.value = "";
    barcodeField.dispatchEvent(new Event("input", { bubbles: true }));
    barcodeField.focus();
});

if (catalog.length) {
    const nameField = productForm.elements.namedItem("name");
    const categoryField = productForm.elements.namedItem("category_id");
    const options = document.getElementById("product-barcode-suggestions");
    const hint = document.getElementById("product-barcode-hint");
    const existingLink = document.getElementById("existing-product-link");
    let automaticBarcode = "";
    let automaticCategory = "";
    const filledProductFields = new Map();
    const normalizedName = () => nameField.value.trim().toLocaleLowerCase("kk");

    barcodeField.setAttribute("aria-describedby", `${barcodeField.getAttribute("aria-describedby")} product-barcode-hint`);

    function showExistingProduct() {
        const product = productsByBarcode.get(barcodeField.value.trim());
        existingLink.hidden = !product;
        if (product) {
            existingLink.href = product.edit_url;
        }
    }

    function selectCategory(category) {
        if (category) {
            automaticCategory = categoryField.value = String(category);
            validate(categoryField);
        } else if (automaticCategory && categoryField.value === automaticCategory) {
            automaticCategory = categoryField.value = "";
        }
    }

    function fillProductFields(product) {
        const values = {
            purchase_price: product.purchase_price.replace(/\.00$/, ""),
            sale_price: product.sale_price,
            min_quantity: product.min_quantity,
            unit: product.unit,
        };
        for (const [key, value] of Object.entries(values)) {
            const field = productForm.elements.namedItem(key);
            field.value = String(value);
            previousValues.set(field, field.value);
            filledProductFields.set(field, field.value);
            validate(field);
        }
    }

    function updateProduct(fill) {
        const name = normalizedName();
        const matches = catalog.filter((product) => product.name.toLocaleLowerCase("kk") === name);
        options.replaceChildren(...matches.map((product) => new Option(product.barcode)));
        hint.hidden = matches.length < 2;
        hint.textContent = "Бұл атаумен бірнеше тауар бар. Штрихкодты тізімнен таңдаңыз.";
        if (fill) {
            if (matches.length === 1) {
                barcodeField.value = automaticBarcode = matches[0].barcode;
            } else if (automaticBarcode && barcodeField.value === automaticBarcode) {
                barcodeField.value = automaticBarcode = "";
            }
            validate(barcodeField);
        }
        if (fill || !categoryField.value) {
            const selected = matches.find((product) => product.barcode === barcodeField.value);
            const categories = new Set(matches.map((product) => product.category_id));
            selectCategory(selected?.category_id ?? (categories.size === 1 ? matches[0].category_id : null));
            if (fill && selected) {
                fillProductFields(selected);
            } else if (fill) {
                for (const [field, previous] of filledProductFields) {
                    if (field.value === previous) {
                        field.value = "";
                        previousValues.set(field, "");
                    }
                }
                filledProductFields.clear();
            }
        }
        showExistingProduct();
    }

    nameField.addEventListener("input", () => updateProduct(true));
    barcodeField.addEventListener("input", () => {
        const product = productsByBarcode.get(barcodeField.value.trim());
        if (!product) {
            showExistingProduct();
            return;
        }
        automaticBarcode = "";
        nameField.value = product.name;
        selectCategory(product.category_id);
        fillProductFields(product);
        validate(nameField);
        updateProduct(false);
    });
    categoryField.addEventListener("change", () => { automaticCategory = ""; });
    updateProduct(Boolean(nameField.value && !barcodeField.value));
}

productForm.addEventListener("submit", (event) => {
    let firstInvalid;
    for (const field of fields) {
        if (!validate(field) && !firstInvalid) {
            firstInvalid = field;
        }
    }
    if (firstInvalid) {
        event.preventDefault();
        firstInvalid.focus();
    }
});
productForm.noValidate = true;
