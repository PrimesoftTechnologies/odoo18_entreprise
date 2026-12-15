from odoo import api, fields, models

ACCOUNT_DOMAIN = "[('deprecated', '=', False)]"


class ProductCategory(models.Model):
    _inherit = 'product.category'

    mia_enabled = fields.Boolean(
        string='Manual Inventory Accounting',
        default=True,
        help="When the category uses Manual inventory valuation, propose journal entries for its "
             "stock movements (receipts, consumptions, deliveries, scraps, adjustments, returns).",
    )
    mia_journal_id = fields.Many2one(
        'account.journal', string='Inventory Accounting Journal', company_dependent=True,
        check_company=True, domain="[('type', '=', 'general')]",
        help="Journal proposed for manual inventory entries. Falls back to the category Stock Journal.")
    mia_consumption_account_id = fields.Many2one(
        'account.account', string='Default Consumption Expense Account', company_dependent=True,
        check_company=True, domain=ACCOUNT_DOMAIN, ondelete='restrict',
        help="Debited when stock is issued for internal consumption and no consumption purpose "
             "account applies. Falls back to the destination location account, then the expense account.")
    mia_scrap_account_id = fields.Many2one(
        'account.account', string='Default Scrap Expense Account', company_dependent=True,
        check_company=True, domain=ACCOUNT_DOMAIN, ondelete='restrict')
    mia_gain_account_id = fields.Many2one(
        'account.account', string='Inventory Adjustment Gain Account', company_dependent=True,
        check_company=True, domain=ACCOUNT_DOMAIN, ondelete='restrict')
    mia_loss_account_id = fields.Many2one(
        'account.account', string='Inventory Adjustment Loss Account', company_dependent=True,
        check_company=True, domain=ACCOUNT_DOMAIN, ondelete='restrict')

    def _mia_is_eligible(self, company=None):
        """True when products of this category are handled by the module in `company`."""
        self.ensure_one()
        categ = self.with_company(company) if company else self
        return categ.mia_enabled and categ.property_valuation == 'manual_periodic'

    def _mia_journal(self, company):
        self.ensure_one()
        categ = self.with_company(company)
        journal = categ.mia_journal_id or categ.property_stock_journal
        if not journal:
            journal = self.env['account.journal'].with_company(company).search([
                *self.env['account.journal']._check_company_domain(company),
                ('type', '=', 'general'),
            ], limit=1)
        return journal

    @api.model
    def _mia_ineligibility_reason(self, product, company):
        """Human readable reason why `product` is not processed, or False."""
        categ = product.categ_id.with_company(company)
        if not product.is_storable:
            return self.env._('Not a storable product (no stock valuation)')
        if categ.property_valuation == 'real_time':
            return self.env._('Automated valuation: Odoo posts the entry itself')
        if not categ.mia_enabled:
            return self.env._('Manual inventory accounting disabled on the category')
        return False
