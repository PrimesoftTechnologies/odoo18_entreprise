/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { ExpenseListController } from "@hr_expense/views/list/expense_list_controller";

patch(ExpenseListController.prototype, {
    get showCreateReport() {
        return true;
    },
});