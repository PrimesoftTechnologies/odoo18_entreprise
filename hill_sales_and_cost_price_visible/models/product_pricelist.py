# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ProductPricelist(models.Model):
    _inherit = 'product.pricelist'

    product_search = fields.Char(string="Search Product", store=False)

    # Many2many non-stored (virtual) ili isiharibu wala ku-unlink item_ids halisi
    filtered_item_ids = fields.Many2many(
        'product.pricelist.item',
        string="Filtered Price Rules",
        compute='_compute_filtered_item_ids',
        inverse='_inverse_filtered_item_ids',
    )

    @api.depends('product_search', 'item_ids', 'item_ids.price', 'item_ids.min_quantity',
                 'item_ids.date_start', 'item_ids.date_end', 'item_ids.name')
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

    def _inverse_filtered_item_ids(self):
        # Mabadiliko ya fields kwenye kila item (price, min_quantity, dates, n.k.)
        # tayari yanahifadhiwa moja kwa moja kwenye product.pricelist.item records.
        # Hatutaki ku-unlink item zisizo kwenye filter.
        for rec in self:
            rec.filtered_item_ids._compute_name() if hasattr(rec.filtered_item_ids, '_compute_name') else None

    @api.model
    def _merge_filtered_commands(self, vals):
        """Safisha filtered_item_ids commands zisilete (6, 0, ids) inayofuta item_ids."""
        if 'filtered_item_ids' in vals:
            vals.pop('filtered_item_ids')
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._merge_filtered_commands(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._merge_filtered_commands(vals)
        return super().write(vals)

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
                (self.env.ref('hill_sales_and_cost_price_visible.product_pricelist_item_list_custom').id, 'list'),
                (False, 'form'),
            ],
            'search_view_id': self.env.ref(
                'hill_sales_and_cost_price_visible.product_pricelist_item_search_custom').id,
            'domain': [('pricelist_id', '=', self.id)],
            'context': {'default_pricelist_id': self.id},
        }