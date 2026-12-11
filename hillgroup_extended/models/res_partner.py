from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    customer_specific_pricing = fields.Boolean(
        string='Customer-Specific Pricing',
        help='Use the product prices defined below on quotations and sales orders for this customer. '
             'Products without a price here keep using the pricelist.')
    customer_product_price_ids = fields.One2many(
        'hillgroup.customer.product.price', 'partner_id', string='Customer Prices')

    def _get_customer_product_price(self, product, company):
        """Customer-specific price record for ``product`` in ``company``, if any applies.

        Contacts use the setting and prices of their commercial entity (the parent company),
        the same way pricelists are inherited.
        """
        partner = self.commercial_partner_id
        if not (partner.customer_specific_pricing and product and company):
            return self.env['hillgroup.customer.product.price']
        return partner.customer_product_price_ids.filtered(
            lambda p: p.product_id == product and p.company_id == company)[:1]
