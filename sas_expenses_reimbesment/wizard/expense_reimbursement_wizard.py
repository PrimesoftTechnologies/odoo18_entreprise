from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ExpenseReimbursementWizard(models.TransientModel):
    _name = 'sas.expense.reimbursement.wizard'
    _description = 'Expense Reimbursement Report Wizard'

    date_from = fields.Date(
        string='Start Date', required=True,
        default=lambda self: fields.Date.today().replace(day=1))
    date_to = fields.Date(
        string='End Date', required=True,
        default=fields.Date.context_today)
    reimbursement = fields.Selection(
        [('yes', 'Yes (Not yet reimbursed)'),
         ('no', 'No (Already reimbursed)')],
        string='Reimbursement', required=True, default='yes')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_from and rec.date_to and rec.date_from > rec.date_to:
                raise ValidationError(_("Start Date must be before End Date."))

    def _get_expenses(self):
        self.ensure_one()
        Expense = self.env['hr.expense']
        if 'is_reimbursed' not in Expense._fields:
            raise UserError(_(
                "The field 'is_reimbursed' does not exist on hr.expense. "
                "Add the module that defines it to the 'depends' of this module."))
        expenses = Expense.search([
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ], order='date, id')
        # filtered in Python so it also works when is_reimbursed is not stored
        want_reimbursed = self.reimbursement == 'no'
        return expenses.filtered(lambda e: bool(e.is_reimbursed) == want_reimbursed)

    def action_print(self):
        self.ensure_one()
        expenses = self._get_expenses()
        if not expenses:
            raise UserError(_("No expenses found for the selected criteria."))
        data = {
            'date_from': fields.Date.to_string(self.date_from),
            'date_to': fields.Date.to_string(self.date_to),
            'reimbursement': self.reimbursement,
            'expense_ids': expenses.ids,
        }
        return self.env.ref(
            'sas_expenses_reimbesment.action_report_expense_reimbursement'
        ).report_action(expenses, data=data)
