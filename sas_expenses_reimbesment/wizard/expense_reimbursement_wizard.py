from odoo import fields, models


class SasExpenseReimbursementWizard(models.TransientModel):
    _name = 'sas.expense.reimbursement.wizard'
    _description = 'Expense Reimbursement Report Wizard'

    date_from = fields.Date(string='Date From')
    date_to = fields.Date(string='Date To')
    partner_id = fields.Many2one('res.partner', string='Customer')
    reimbursement = fields.Selection(
        [
            ('all', 'All'),
            ('yes', 'Already Reimbursed (Yes)'),
            ('no', 'Not Reimbursed (No)'),
        ],
        string='Reimbursement Status',
        default='all',
        required=True,
    )

    def _build_domain(self):
        self.ensure_one()
        domain = []

        active_ids = self.env.context.get('active_ids')
        active_model = self.env.context.get('active_model')
        if (
            active_model == 'hr.expense'
            and active_ids
            and not self.partner_id
            and not self.date_from
            and not self.date_to
            and self.reimbursement == 'all'
        ):
            domain.append(('id', 'in', active_ids))

        if self.partner_id:
            if 'clearance_partner_id' in self.env['hr.expense']._fields:
                domain.append(('clearance_partner_id', '=', self.partner_id.id))

        if self.date_from:
            domain.append(('date', '>=', self.date_from))
        if self.date_to:
            domain.append(('date', '<=', self.date_to))

        if 'is_reimbursed' in self.env['hr.expense']._fields:
            if self.reimbursement == 'yes':
                domain.append(('is_reimbursed', '=', True))
            elif self.reimbursement == 'no':
                domain.append(('is_reimbursed', '=', False))

        return domain

    def action_print(self):
        self.ensure_one()
        expenses = self.env['hr.expense'].search(self._build_domain())
        data = {
            'ids': expenses.ids,
            'model': 'hr.expense',
            'form': {
                'date_from': self.date_from,
                'date_to': self.date_to,
                'partner_id': self.partner_id.id,
                'customer_name': self.partner_id.display_name or '',
                'reimbursement': self.reimbursement,
                'expense_ids': expenses.ids,
            },
        }
        return self.env.ref('sas_expenses_reimbesment.action_report_expense_reimbursement').report_action(
            expenses, data=data
        )