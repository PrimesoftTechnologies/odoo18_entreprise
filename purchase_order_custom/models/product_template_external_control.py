from odoo import api, models
from odoo.exceptions import UserError


class ProductTemplateExternalControl(models.Model):
    _inherit = 'product.template'

    @api.model_create_multi
    def create(self, vals_list):
        current_user = self.env.user
        default_company = self.env.company

        for vals in vals_list:
            company_id = vals.get('company_id') or default_company.id
            company = self.env['res.company'].browse(company_id)
            assigned_creators = company.authorized_product_creator_ids

            if assigned_creators and current_user not in assigned_creators:
                raise UserError(
                    "You are not assigned to create products. "
                    "Only authorized product creators can create products."
                )

        return super().create(vals_list)