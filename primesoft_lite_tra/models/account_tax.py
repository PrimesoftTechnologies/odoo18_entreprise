from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero

from .tra_lite_config import TAX_CODES

STANDARD_RATE = 18.0
ZERO_CODES = ('C', 'D', 'E')


class AccountTax(models.Model):
    _inherit = 'account.tax'

    tralite_tax_code = fields.Selection(
        TAX_CODES, string='TRA Tax Code',
        help='Item tax code sent to the provider. Required on every 0% tax, because zero rated, '
             'special relief and exempt are all 0%. An 18% tax without a code is sent as A.')

    @api.constrains('tralite_tax_code', 'amount', 'amount_type')
    def _check_tralite_tax_code(self):
        for tax in self.filtered('tralite_tax_code'):
            if tax.amount_type == 'group':
                raise ValidationError(_('Tax "%s" is a group. Set the TRA Tax Code on the taxes inside it.', tax.name))
            is_standard = (tax.amount_type in ('percent', 'division')
                           and float_compare(tax.amount, STANDARD_RATE, precision_digits=4) == 0)
            if tax.tralite_tax_code == 'A' and not is_standard:
                raise ValidationError(_('Tax "%s" has TRA code A (Standard 18%%), but its rate is not 18%%.', tax.name))
            if tax.tralite_tax_code in ZERO_CODES and not float_is_zero(tax.amount, precision_digits=4):
                raise ValidationError(_('Tax "%s" has a TRA code for goods without VAT, but its rate is not 0%%.', tax.name))

    def _tralite_item_code(self, label):
        """The TRA letter for a line carrying these taxes (works on an empty recordset)."""
        taxes = self.flatten_taxes_hierarchy()
        codes = set(taxes.filtered('tralite_tax_code').mapped('tralite_tax_code'))
        if len(codes) > 1:
            raise UserError(_('Line "%(line)s" has taxes with different TRA codes (%(codes)s). '
                              'A line can only be reported under one code.',
                              line=label, codes=', '.join(sorted(codes))))
        if codes:
            return codes.pop()
        if not taxes:
            default = self.env['tra.lite.config']._find_config(self.company_id[:1] or self.env.company).default_tax_code
            if default:
                return default
            raise UserError(_('Line "%s" has no tax, so its TRA code is unknown. Put a tax on the line, '
                              'or set Tax Code for Lines Without Tax in the TRA Lite settings.', label))
        if any(t.amount_type in ('percent', 'division')
               and float_compare(t.amount, STANDARD_RATE, precision_digits=4) == 0 for t in taxes):
            return 'A'
        raise UserError(_('Tax "%(tax)s" on line "%(line)s" has no TRA Tax Code. Set it under '
                          'Accounting > Configuration > Taxes.', tax=taxes[0].name, line=label))
