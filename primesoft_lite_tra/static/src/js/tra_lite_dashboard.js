/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const CANDIDATE_FIELDS = {
    receipt_number: ["receipt_number", "tra_receipt_number", "rct_num", "name"],
    invoice: ["invoice_name", "invoice_number", "move_name", "invoice_id", "move_id", "name"],
    date: ["receipt_date", "date", "create_date"],
    amount: ["amount", "amount_total", "total_amount", "gross_amount", "total"],
    tax: ["tax", "tax_amount", "vat_amount", "vat", "amount_tax"],
    status: ["status", "state", "tra_status"],
};

export class TraLiteDashboard extends Component {
    static template = "primesoft_lite_tra.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            data: null,
            api: null,
            syncing: false,
            syncError: null,
            receipts: [],
            receiptFieldMap: {},
            receiptsLoading: false,
            receiptSearch: "",
            receiptStatus: "all",
            receiptLimit: 10,
        });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("tra.lite.receipt", "get_dashboard_data", []);
        this.loadApiTotals();
        await this.resolveReceiptFields();
        await this.loadReceipts();
    }

    async loadApiTotals() {
        this.state.api = null;
        this.state.api = await this.orm.call("tra.lite.receipt", "get_dashboard_api_totals", []);
    }

    async resolveReceiptFields() {
        try {
            const modelFields = await this.orm.call("tra.lite.receipt", "fields_get", [], {
                attributes: ["type"],
            });
            const map = {};
            for (const [key, candidates] of Object.entries(CANDIDATE_FIELDS)) {
                map[key] = candidates.find((f) => Boolean(modelFields[f])) || null;
            }
            this.state.receiptFieldMap = map;
        } catch {
            this.state.receiptFieldMap = {
                receipt_number: "receipt_number",
                invoice: null,
                date: "receipt_date",
                amount: null,
                tax: null,
                status: "status",
            };
        }
    }

    fieldValue(rec, key) {
        const fname = this.state.receiptFieldMap?.[key];
        if (!fname || !(fname in rec)) {
            return null;
        }
        const val = rec[fname];
        if (Array.isArray(val)) {
            return val[1] ?? null;
        }
        return val;
    }

    buildReceiptDomain() {
        const domain = [];
        const statusField = this.state.receiptFieldMap?.status;
        if (statusField && this.state.receiptStatus && this.state.receiptStatus !== "all") {
            domain.push([statusField, "=", this.state.receiptStatus]);
        }
        const term = (this.state.receiptSearch || "").trim();
        if (term) {
            const searchFields = [
                this.state.receiptFieldMap?.receipt_number,
                this.state.receiptFieldMap?.invoice,
            ].filter((f, idx, arr) => f && arr.indexOf(f) === idx);

            if (searchFields.length === 2) {
                domain.push("|", [searchFields[0], "ilike", term], [searchFields[1], "ilike", term]);
            } else if (searchFields.length === 1) {
                domain.push([searchFields[0], "ilike", term]);
            }
        }
        return domain;
    }

    async loadReceipts() {
        this.state.receiptsLoading = true;
        try {
            const map = this.state.receiptFieldMap || {};
            const fields = [...new Set(Object.values(map).filter(Boolean))];
            if (!fields.length) {
                this.state.receipts = [];
                return;
            }
            const limit = Number(this.state.receiptLimit) || 10;
            this.state.receipts = await this.orm.searchRead(
                "tra.lite.receipt",
                this.buildReceiptDomain(),
                fields,
                { limit, order: "id desc" }
            );
        } catch {
            this.state.receipts = [];
        } finally {
            this.state.receiptsLoading = false;
        }
    }

    async applyReceiptFilter() {
        await this.loadReceipts();
    }

    async selectStatusFilter(statusKey) {
        this.state.receiptStatus = this.state.receiptStatus === statusKey ? "all" : statusKey;
        await this.loadReceipts();
    }

    async resetReceiptFilter() {
        this.state.receiptSearch = "";
        this.state.receiptStatus = "all";
        await this.loadReceipts();
    }

    async sync() {
        this.state.syncing = true;
        this.state.syncError = null;
        try {
            const result = await this.orm.call("tra.lite.receipt", "action_dashboard_sync", []);
            this.state.syncError = result.error || null;
            await this.load();
        } finally {
            this.state.syncing = false;
        }
    }

    money(value) {
        return new Intl.NumberFormat(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(value || 0);
    }

    get monthDifference() {
        return (this.state.api?.month_amount || 0) - (this.state.data?.totals?.[2]?.value || 0);
    }

    get statusChartMax() {
        let success = 0;
        let pending = 0;
        let failed = 0;

        for (const rec of this.state.receipts || []) {
            const st = String(this.fieldValue(rec, "status") || "").toLowerCase();
            if (st === "success") {
                success += 1;
            } else if (st === "failed") {
                failed += 1;
            } else {
                pending += 1;
            }
        }
        return Math.max(success, pending, failed, 1);
    }

    get statusChartData() {
        let success = 0;
        let pending = 0;
        let failed = 0;

        for (const rec of this.state.receipts || []) {
            const st = String(this.fieldValue(rec, "status") || "").toLowerCase();
            if (st === "success") {
                success += 1;
            } else if (st === "failed") {
                failed += 1;
            } else {
                pending += 1;
            }
        }

        const maxVal = this.statusChartMax;
        return [
            {
                key: "success",
                label: "Success",
                shortLabel: "Success",
                count: success,
                percent: Math.round((success / maxVal) * 100),
                tone: "success",
            },
            {
                key: "pending",
                label: "Pending / Unknown",
                shortLabel: "Pending",
                count: pending,
                percent: Math.round((pending / maxVal) * 100),
                tone: "warning",
            },
            {
                key: "failed",
                label: "Failed",
                shortLabel: "Failed",
                count: failed,
                percent: Math.round((failed / maxVal) * 100),
                tone: "danger",
            },
        ];
    }

    get kpis() {
        const d = this.state.data;
        const [failed, unknown, missing] = d.attention;
        return [
            {
                label: "Sales This Month",
                value: this.money(d.totals[2].value),
                currency: true,
                hint: `${d.totals[0].value} receipts today`,
                icon: "fa-line-chart",
                tone: "success",
                action: "primesoft_lite_tra.action_tra_lite_receipt",
            },
            { label: failed.label, value: failed.value, hint: failed.hint, icon: "fa-exclamation-triangle", tone: "danger", item: failed },
            { label: unknown.label, value: unknown.value, hint: unknown.hint, icon: "fa-question-circle-o", tone: "warning", item: unknown },
            { label: missing.label, value: missing.value, hint: missing.hint, icon: "fa-file-text-o", tone: "info", item: missing },
        ];
    }

    openList(name, resModel, domain) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: resModel,
            domain,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    openReceipt(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "tra.lite.receipt",
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openAction(xmlId) {
        this.action.doAction(xmlId);
    }
}

registry.category("actions").add("primesoft_lite_tra.dashboard", TraLiteDashboard);