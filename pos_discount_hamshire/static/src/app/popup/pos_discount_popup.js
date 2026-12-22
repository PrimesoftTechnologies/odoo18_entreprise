/** @odoo-module */
import { Component, useState, useRef, onMounted } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export class PosDiscountPopup extends Component {
    static template = "pos_discount_hamshire.PosDiscountPopup";
    static components = { Dialog };
    static props = ["*"];

    setup() {
        this.pos = useService("pos");
        this.state = useState({ value: "", error: "" });
        this.inputRef = useRef("input");
        onMounted(() => this.inputRef.el?.focus());
    }

    get suffix() {
        return this.pos.currency?.symbol || "";
    }

    confirm() {
        const value = parseFloat(this.state.value);
        if (!value || value <= 0) {
            this.state.error = _t("Please enter a discount greater than 0.");
            return;
        }
        this.props.getPayload({ value });
        this.props.close();
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.confirm();
        }
    }

    discard() {
        this.props.close();
    }
}
