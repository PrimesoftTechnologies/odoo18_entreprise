from odoo import api, models


class ExpenseReimbursementReport(models.AbstractModel):
    _name = 'report.sas_expenses_reimbesment.report_expense_reimbursement'
    _description = 'Expense Reimbursement PDF Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        form = data.get('form', {})
        expense_ids = form.get('expense_ids') if 'expense_ids' in form else (docids or [])
        docs = self.env['hr.expense'].browse(expense_ids)

        status_map = {
            'all': 'All',
            'yes': 'Already Reimbursed (Yes)',
            'no': 'Not Reimbursed (No)',
        }
        reimb_key = form.get('reimbursement', 'all')

        totals_by_currency = {}
        for rec in docs:
            curr = rec.currency_id or rec.company_id.currency_id
            if curr:
                amount = rec.total_amount if 'total_amount' in rec._fields else 0.0
                totals_by_currency.setdefault(curr.id, {'currency': curr, 'amount': 0.0})
                totals_by_currency[curr.id]['amount'] += amount

        return {
            'doc_ids': docs.ids,
            'doc_model': 'hr.expense',
            'docs': docs,
            'date_from': form.get('date_from') or '-',
            'date_to': form.get('date_to') or '-',
            'employee_name': form.get('employee_name') or 'All Employees',
            'status_label': status_map.get(reimb_key, 'All'),
            'count': len(docs),
            'totals': list(totals_by_currency.values()),
        }