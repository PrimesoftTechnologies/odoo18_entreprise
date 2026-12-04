from odoo import api, fields, models


class ProductPricelist(models.Model):
    _inherit = 'product.pricelist'

    # Typed by the user, never saved to the database
    product_search = fields.Char(string="Search Product", store=False)

    # Read-only filtered view of item_ids, recomputed as the user types
    filtered_item_ids = fields.One2many(
        'product.pricelist.item',
        'pricelist_id',
        string="Filtered Price Rules",
        compute='_compute_filtered_item_ids',
    )

    @api.depends('product_search', 'item_ids')
    def _compute_filtered_item_ids(self):
        for rec in self:
            term = (rec.product_search or '').strip().lower()
            items = rec.item_ids
            if term:
                items = items.filtered(
                    lambda i: term in (i.name or '').lower()
                    or term in (i.product_tmpl_id.display_name or '').lower()
                    or term in (i.product_tmpl_id.default_code or '').lower()
                    or term in (i.product_id.display_name or '').lower()
                    or term in (i.product_id.default_code or '').lower()
                    or term in (i.categ_id.display_name or '').lower()
                )
            rec.filtered_item_ids = items

    def action_open_price_rules(self):
        """Open all price rules of this pricelist in a full list view
        with a proper search bar, filters and group by."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Price Rules - {self.name}',
            'res_model': 'product.pricelist.item',
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('hill_pricelist_search.product_pricelist_item_list_custom').id, 'list'),
                (False, 'form'),
            ],
            'search_view_id': self.env.ref(
                'hill_pricelist_search.product_pricelist_item_search_custom').id,
            'domain': [('pricelist_id', '=', self.id)],
            'context': {'default_pricelist_id': self.id},
        }