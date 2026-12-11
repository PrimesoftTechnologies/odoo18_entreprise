from odoo import models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _get_customer_product_price(self):
        """Customer-specific price record applying to this line (empty if none)."""
        self.ensure_one()
        if not self.product_id or self.display_type:
            return self.env['hillgroup.customer.product.price']
        # sudo: prices must also apply in flows run by users without access to the price
        # table (e.g. eCommerce / portal); only the matching record is read.
        return self.order_id.partner_id.sudo()._get_customer_product_price(
            self.product_id, self.company_id or self.order_id.company_id)

    def _compute_pricelist_item_id(self):
        # A customer-specific price replaces the pricelist rule entirely, so no pricelist
        # rule (and hence no pricelist discount) is attached to such lines.
        super()._compute_pricelist_item_id()
        for line in self:
            if line.pricelist_item_id and line._get_customer_product_price():
                line.pricelist_item_id = False

    def _get_pricelist_price(self):
        customer_price = self._get_customer_product_price()
        if customer_price:
            return customer_price._get_price_for(
                currency=self.currency_id,
                uom=self.product_uom,
                company=self.company_id or self.order_id.company_id,
                date=self._get_order_date(),
            )
        return super()._get_pricelist_price()
