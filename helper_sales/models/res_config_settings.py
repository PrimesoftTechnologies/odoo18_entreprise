# -*- coding: utf-8 -*-

from datetime import timedelta
from dateutil.relativedelta import relativedelta
from odoo import api, models, fields, _


class ResCompany(models.Model):
    _inherit = 'res.company'

    account_reviewer_ids = fields.Many2many(
        'res.users', 'company_account_reviewer_rel',
        'company_id', 'user_id', string="Account Reviewers"
    )
    use_amount_ratio = fields.Boolean(
        string='Ordered Weight',
        default=False,
        help='Enable Ordered Weight on products, sales order lines, and sales reports for this company.',
    )


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    payment_pending_enabled = fields.Boolean(
        string='Restrict Unfinished Payments',
        config_parameter='helper_sales.payment_pending_enabled',
        default=False,
        help="When checked, block a new payment if the customer has a Draft / In Process "
             "payment older than the configured time limit.",
    )
    payment_pending_days = fields.Integer(
        string='Time allowed for an unfinished payment',
        config_parameter='helper_sales.payment_pending_days',
        default=1,
        help="A customer with a Draft / In Process payment older than this time "
             "cannot get a new payment until the old one is completed.",
    )
    payment_pending_unit = fields.Selection(
        [
            ('minutes', 'Minutes'),
            ('hours', 'Hours'),
            ('days', 'Days'),
            ('weeks', 'Weeks'),
            ('months', 'Months'),
        ],
        string='Time unit',
        config_parameter='helper_sales.payment_pending_unit',
        default='days',
    )
    account_reviewer_ids = fields.Many2many(
        'res.users', related='company_id.account_reviewer_ids',
        readonly=False, string="Account Reviewers"
    )

    @api.model
    def _get_payment_pending_rule(self):
        """
        Returns (enabled, cutoff_datetime, label):
- enabled: bool (True if check button is ticked)
- cutoff_datetime: datetime or False (payments with create_date < cutoff_datetime are blocked)
- label: str (e.g. '3 days' or '2 months')
        """
        params = self.env['ir.config_parameter'].sudo()
        enabled = params.get_param('helper_sales.payment_pending_enabled', 'False') == 'True'
        if not enabled:
            return False, False, ''

        try:
            value = max(int(params.get_param('helper_sales.payment_pending_days', '1')), 0)
        except (TypeError, ValueError):
            value = 1

        unit = params.get_param('helper_sales.payment_pending_unit', 'days')
        if unit not in ('minutes', 'hours', 'days', 'weeks', 'months'):
            unit = 'days'

        now = fields.Datetime.now()
        if unit == 'months':
            cutoff = now - relativedelta(months=value)
        else:
            cutoff = now - timedelta(**{unit: value})

        return True, cutoff, "%s %s" % (value, unit)

    def action_generate_product_references(self):
        """Inazalisha Internal Reference kwa bidhaa zisizo na code kwa mfululizo tofauti wa kila kategoria."""
        products = self.env['product.template'].search(
            ['|', ('default_code', '=', False), ('default_code', '=', ''), ('categ_id', '!=', False)],
            order='categ_id, id',
        )

        count = 0
        for product in products:
            generated_ref = product.categ_id.generate_next_product_reference()
            if generated_ref:
                product.write({'default_code': generated_ref})
                count += 1

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Success!'),
                'message': _('Internal Reference codes for %s products have been generated successfully.') % count,
                'sticky': False,
                'type': 'success',
            }
        }