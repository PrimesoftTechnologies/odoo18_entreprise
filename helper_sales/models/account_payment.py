from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountPaymentInherit(models.Model):
    _inherit = 'account.payment'

    @api.model_create_multi
    def create(self, vals_list):
        enabled, cutoff, label = self.env['res.config.settings']._get_payment_pending_rule()

        if enabled and cutoff:
            partner_model = self.env['res.partner']
            for vals in vals_list:
                raw_partner_id = vals.get('partner_id')
                if raw_partner_id:
                    partner = partner_model.browse(raw_partner_id).commercial_partner_id
                    unfinished_payment = self.search([
                        ('partner_id', '=', partner.id),
                        ('state', 'in', ['draft', 'in_process']),
                        ('create_date', '<', cutoff),
                    ], order='create_date asc', limit=1)

                    if unfinished_payment:
                        raise UserError(_(
                            "This customer has a previous payment that is still incomplete, "
                            "and more than %s have passed! "
                            "Please complete the previous payment before creating a new one.",
                            label,
                        ))

        return super().create(vals_list)

    def write(self, vals):
        """ Hii hukagua kama malipo yamefanyiwa reconciliation kwenye Bank Dashboard ili yabadilike kuwa paid """
        res = super().write(vals)
        if not self.env.context.get('skip_reconciled_paid_sync'):
            to_mark_paid = self.filtered(lambda p: p.state == 'in_process' and p.is_reconciled)
            if to_mark_paid:
                super(AccountPaymentInherit, to_mark_paid.with_context(skip_reconciled_paid_sync=True)).write({
                    'state': 'paid'
                })
        return res