import re

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    tralite_tin = fields.Char(string='TRA TIN', help='Taxpayer Identification Number, 9 digits, e.g. 100-985-912.')
    tralite_vrn = fields.Char(string='TRA VRN', help='VAT Registration Number. Sent by the Simple endpoint only.')

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + ['tralite_tin', 'tralite_vrn']

    def _tralite_get_tin(self):
        """The customer's TIN as 9 digits, or '' when there is none. Falls back to the Tax ID."""
        self.ensure_one()
        partner = self.commercial_partner_id
        for value in (partner.tralite_tin, partner.vat):
            digits = re.sub(r'\D', '', value or '')
            if len(digits) == 9:
                return digits
        return ''

    @api.constrains('tralite_tin')
    def _check_tralite_tin(self):
        for partner in self:
            if partner.tralite_tin and not re.fullmatch(r'\d{9}', re.sub(r'[\s-]', '', partner.tralite_tin)):
                raise ValidationError(_('TIN must be 9 digits, for example 100-985-912.'))
