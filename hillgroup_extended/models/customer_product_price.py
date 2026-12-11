from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CustomerProductPrice(models.Model):
    _name = 'hillgroup.customer.product.price'
    _description = 'Customer-Specific Product Price'
    _order = 'partner_id, company_id, product_id'
    _check_company_auto = True

    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True,
        ondelete='cascade', check_company=True)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True, index=True,
        ondelete='cascade', check_company=True, domain="[('sale_ok', '=', True)]")
    product_uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    list_price = fields.Float(
        related='product_id.lst_price', string='Sales Price', digits='Product Price')
    price = fields.Monetary(string='Customer Price', required=True, currency_field='currency_id')
    currency_id = fields.Many2one(
        'res.currency', string='Currency', required=True,
        compute='_compute_currency_id', store=True, readonly=False, precompute=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True,
        default=lambda self: self.env.company)

    _sql_constraints = [
        ('partner_product_company_uniq', 'unique(partner_id, product_id, company_id)',
         'This product already has a customer-specific price for this customer and company.'),
    ]

    @api.depends('company_id')
    def _compute_currency_id(self):
        for rec in self:
            rec.currency_id = rec.company_id.currency_id or self.env.company.currency_id

    @api.constrains('price')
    def _check_price(self):
        if any(rec.price < 0 for rec in self):
            raise ValidationError(_('A customer-specific price cannot be negative.'))

    def _get_price_for(self, currency, uom, company, date):
        """Return this price converted to the given currency and unit of measure."""
        self.ensure_one()
        price = self.currency_id._convert(self.price, currency, company, date or fields.Date.today())
        if uom and uom != self.product_id.uom_id:
            price = self.product_id.uom_id._compute_price(price, uom)
        return price
