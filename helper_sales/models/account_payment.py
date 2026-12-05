from odoo import models, fields, api
from odoo.exceptions import UserError


class AccountPaymentInherit(models.Model):
    _inherit = 'account.payment'

    @api.model_create_multi
    def create(self, vals_list):
        enabled, cutoff, label = self.env['res.config.settings']._get_payment_pending_rule()

        if enabled and cutoff:
            for vals in vals_list:
                partner_id = vals.get('partner_id')
                if partner_id:
                    unfinished_payment = self.search([
                        ('partner_id', '=', partner_id),
                        ('state', 'in', ['draft', 'in_process']),
                        ('create_date', '!=', False),
                    ], order='create_date asc', limit=1)

                    if unfinished_payment and unfinished_payment.create_date < cutoff:
                        raise UserError(
                            "This customer has a previous payment that is still incomplete, "
                            "and more than %s have passed! "
                            "Please complete the previous payment before creating a new one." % label
                        )

        return super().create(vals_list)

    def write(self, vals):
        """ Hii hukagua kama malipo yamefanyiwa reconciliation kwenye Bank Dashboard ili yabadilike kuwa paid """
        res = super().write(vals)
        to_mark_paid = self.filtered(lambda p: p.state == 'in_process' and p.is_reconciled)
        if to_mark_paid:
            super(AccountPaymentInherit, to_mark_paid).write({'state': 'paid'})
        return res