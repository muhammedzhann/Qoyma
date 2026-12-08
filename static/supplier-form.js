const phoneInput = document.querySelector("#supplier-phone");
const digitsOnly = (value) => value.replace(/[^0-9]/g, "");

phoneInput.addEventListener("input", () => {
    const digits = digitsOnly(phoneInput.value);
    if (digits !== phoneInput.value) {
        const caret = digitsOnly(phoneInput.value.slice(0, phoneInput.selectionStart)).length;
        phoneInput.value = digits;
        phoneInput.setSelectionRange(caret, caret);
    }
});

const companySelect = document.querySelector("#supplier-company");

if (companySelect) {
    const form = companySelect.form;
    const nameInput = form.elements.namedItem("name");
    const addressInput = form.elements.namedItem("address");
    const previous = new Map();

    function updateCompany(initial = false) {
        const {address = "", phone = ""} = companySelect.selectedOptions[0].dataset;
        const values = [[addressInput, address], [phoneInput, digitsOnly(phone)]];
        for (const [field, value] of values) {
            if (initial ? !field.value : value || field.value === previous.get(field)) {
                field.value = value;
            }
            previous.set(field, value);
        }
        nameInput.required = companySelect.value === "custom";
    }

    companySelect.addEventListener("change", () => updateCompany());
    updateCompany(true);
}
