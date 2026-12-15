from odoo import fields, models


class StockLocation(models.Model):
    _inherit = 'stock.location'

    mia_valuation_account_id = fields.Many2one(
        'account.account', string='Manual Valuation Account', check_company=True,
        domain="[('deprecated', '=', False)]",
        help="Manual inventory accounting only: inventory account holding the value of manually valued "
             "products stored in this location (and its children), instead of the category's stock "
             "valuation account. Internal transfers between locations with different accounts produce "
             "an accounting event; transfers between locations sharing an account never do.")

    def _mia_inventory_account(self, product):
        """Inventory account for `product` in this location (closest parent override first)."""
        self.ensure_one()
        location = self
        while location:
            if location.mia_valuation_account_id:
                return location.mia_valuation_account_id
            location = location.location_id
        company = self.company_id or self.env.company
        return product.categ_id.with_company(company).property_stock_valuation_account_id
