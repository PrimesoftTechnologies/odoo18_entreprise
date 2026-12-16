/** @odoo-module **/
import { Component, reactive, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Animation timing (ms). Keep in sync with --ptr-print / --ptr-delay in tra_lite_receipt_popup.scss
const CARD_DROP_MS = 500;
const PRINT_MS = 2600;

export const traReceiptState = reactive({
    visible: false,
    leaving: false,
    phase: "printing", // "printing" | "done"
    snap: null,
    token: 0,
});

let timers = [];
const clearTimers = () => {
    timers.forEach(clearTimeout);
    timers = [];
};

export function hideTraReceipt() {
    clearTimers();
    if (!traReceiptState.visible) {
        return;
    }
    traReceiptState.leaving = true;
    timers.push(
        setTimeout(() => {
            traReceiptState.visible = false;
            traReceiptState.leaving = false;
            traReceiptState.snap = null;
        }, 450)
    );
}

export function showTraReceipt(snap) {
    clearTimers();
    Object.assign(traReceiptState, {
        visible: true,
        leaving: false,
        phase: "printing",
        snap,
        token: traReceiptState.token + 1,
    });
    timers.push(
        setTimeout(() => {
            traReceiptState.phase = "done";
        }, CARD_DROP_MS + PRINT_MS)
    );
    // no auto-hide: the card stays until the user presses Done (or the cross)
}

export class TraReceiptPopup extends Component {
    static template = "primesoft_lite_tra.ReceiptPopup";
    static props = {};

    setup() {
        this.state = useState(traReceiptState);
        this.orm = useService("orm");
        this.action = useService("action");
    }
    close() {
        hideTraReceipt();
    }
    async print() {
        const snap = this.state.snap;
        if (!snap?.receiptId) {
            return;
        }
        const report = await this.orm.call("tra.lite.receipt", "action_print_receipt", [[snap.receiptId]]);
        await this.action.doAction(report);
    }
    onImgError(ev) {
        ev.target.style.display = "none";
    }
}

registry.category("main_components").add("TraReceiptPopup", { Component: TraReceiptPopup });

// Client action returned right after the success notification: show the receipt, then go on.
registry.category("actions").add("tra_lite_show_receipt", (env, action) => {
    const params = action.params || {};
    if (params.snapshot) {
        showTraReceipt(params.snapshot);
    }
    return params.next;
});
