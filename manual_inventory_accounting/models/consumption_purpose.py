from odoo import api, fields, models


class ConsumptionPurpose(models.Model):
    _name = 'mia.consumption.purpose'
    _description = 'Inventory Consumption Purpose'
    _order = 'sequence, name'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company,
        help="Leave empty to share the purpose between companies (accounts stay company specific).")
    account_id = fields.Many2one(
        'account.account', string='Default Expense Account', company_dependent=True,
        domain="[('deprecated', '=', False)]", ondelete='restrict',
        help="Debited when stock is consumed for this purpose (per company).")
    account_line_ids = fields.One2many(
        'mia.consumption.purpose.account', 'purpose_id', string='Category Specific Accounts')
    description = fields.Text()

    _sql_constraints = [
        ('code_company_uniq', 'unique(code, company_id)', 'The purpose code must be unique per company.'),
    ]

    def _get_account(self, categ, company):
        """Expense account for `categ` in `company`: category override (closest parent first),
        then the purpose default account."""
        self.ensure_one()
        lines = self.account_line_ids.filtered(lambda l: l.company_id == company)
        categ_cursor = categ
        while categ_cursor:
            line = lines.filtered(lambda l: l.categ_id == categ_cursor)[:1]
            if line:
                return line.account_id
            categ_cursor = categ_cursor.parent_id
        return self.with_company(company).account_id


class ConsumptionPurposeAccount(models.Model):
    _name = 'mia.consumption.purpose.account'
    _description = 'Consumption Purpose Account per Category'
    _check_company_auto = True

    purpose_id = fields.Many2one('mia.consumption.purpose', required=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    categ_id = fields.Many2one('product.category', string='Product Category', required=True)
    account_id = fields.Many2one(
        'account.account', string='Expense Account', required=True, check_company=True,
        domain="[('deprecated', '=', False)]")

    _sql_constraints = [
        ('purpose_categ_company_uniq', 'unique(purpose_id, categ_id, company_id)',
         'Only one account per purpose, category and company.'),
    ]

    @api.onchange('purpose_id')
    def _onchange_purpose_id(self):
        if self.purpose_id.company_id:
            self.company_id = self.purpose_id.company_id
