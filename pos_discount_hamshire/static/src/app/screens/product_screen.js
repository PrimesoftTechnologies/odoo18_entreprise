/** @odoo-module */
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PosDiscountPopup } from "../popup/pos_discount_popup";

// Call the first method that exists (Odoo renamed snake_case -> camelCase between versions)
function callFirst(obj, names, ...args) {
    for (const name of names) {
        if (typeof obj[name] === "function") {
            return obj[name](...args);
        }
    }
    throw new Error("None of these methods exist: " + names.join(", "));
}

patch(ProductScreen.prototype, {
    _hamshireOrder() {
        return this.currentOrder || callFirst(this.pos, ["getOrder", "get_order"]);
    },

    _hamshireLines(order) {
        return [...(order.lines || callFirst(order, ["getOrderlines", "get_orderlines"]))];
    },

    _hamshireSelectedLine(order) {
        if (typeof order.getSelectedOrderline === "function") {
            return order.getSelectedOrderline();
        }
        if (typeof order.get_selected_orderline === "function") {
            return order.get_selected_orderline();
        }
        return order.selected_orderline;
    },

    _hamshireLineName(line) {
        return line.full_product_name || line.product_id?.display_name || _t("a product");
    },

    // Rename the "%" button to "Discount"
    getNumpadButtons() {
        return super.getNumpadButtons(...arguments).map((button) =>
            button.value === "discount" ? { ...button, text: _t("Discount") } : button
        );
    },

    // Open our popup instead of switching numpad to % mode
    onNumpadClick(buttonValue) {
        if (buttonValue === "discount") {
            this.openHamshireDiscountPopup();
            return;
        }
        return super.onNumpadClick(...arguments);
    },

    openHamshireDiscountPopup() {
        const order = this._hamshireOrder();
        const selected = this._hamshireSelectedLine(order);
        if (!selected) {
            return this._hamshireAlert(_t("No product selected"), _t("Please select a product in the cart first."));
        }
        this.dialog.add(PosDiscountPopup, {
            title: _t("Discount"),
            productName: this._hamshireLineName(selected),
            getPayload: ({ value }) => this.applyHamshireDiscount({ value, line: selected }),
        });
    },

    _hamshireAlert(title, body) {
        this.dialog.add(AlertDialog, { title, body });
    },

    // Fixed amount deducted from the selected product line only
    applyHamshireDiscount({ value, line }) {
        const lineTotal =
            (line.qty ?? callFirst(line, ["getQuantity", "get_quantity"])) * line.price_unit;
        if (value > lineTotal) {
            return this._hamshireAlert(
                _t("Invalid amount"),
                _t("The discount is bigger than the line total of: ") + this._hamshireLineName(line)
            );
        }
        // Stored internally as a percentage so receipt/taxes stay correct,
        // but the cashier only ever types an amount.
        callFirst(line, ["setDiscount", "set_discount"], (value / lineTotal) * 100);
    },
});
