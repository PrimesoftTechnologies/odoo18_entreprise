from collections import OrderedDict

from odoo import api, models, _


class ReportExpenseReimbursement(models.AbstractModel):
    _name = 'report.sas_expenses_reimbesment.report_expense_reimbursement'
    _description = 'Expense Reimbursement Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        ids = data.get('expense_ids') or docids
        expenses = self.env['hr.expense'].browse(ids).exists()

        totals = OrderedDict()
        for exp in expenses:
            cur = exp.currency_id
            totals[cur] = totals.get(cur, 0.0) + exp.total_amount
        totals_list = [{'currency': c, 'amount': a} for c, a in totals.items()]

        reimbursement = data.get('reimbursement', 'yes')
        status_label = (_("Not yet reimbursed") if reimbursement == 'yes'
                        else _("Already reimbursed"))
        return {
            'doc_ids': expenses.ids,
            'doc_model': 'hr.expense',
            'docs': expenses,
            'data': data,
            'date_from': data.get('date_from'),
            'date_to': data.get('date_to'),
            'status_label': status_label,
            'totals': totals_list,
            'count': len(expenses),
        }
