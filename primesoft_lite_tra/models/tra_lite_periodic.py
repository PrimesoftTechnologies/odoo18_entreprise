import json

from odoo import models, fields, api, _
from odoo.exceptions import UserError

from .tra_lite_config import check_tralite_access
from .tra_lite_utils import pick, to_float


class TraLitePeriodicReport(models.Model):
    _name = 'tra.lite.periodic.report'
    _description = 'TRA Lite Periodic Report'
    _order = 'id desc'

    date_from = fields.Date(string='From', required=True, readonly=True)
    date_to = fields.Date(string='To', required=True, readonly=True)
    receipts_count = fields.Integer(string='Receipts', readonly=True)
    total_vat = fields.Float(string='Total VAT', digits=(16, 2), readonly=True)
    total_amount = fields.Float(string='Total Amount', digits=(16, 2), readonly=True)
    raw_json = fields.Text(string='Raw Response', readonly=True)
    fetched_by = fields.Many2one('res.users', string='Fetched By', readonly=True)
    fetched_on = fields.Datetime(string='Fetched On', readonly=True)

    @api.depends('date_from', 'date_to')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s → %s' % (rec.date_from, rec.date_to)

    @api.model
    def fetch_report(self, date_from, date_to):
        check_tralite_access(self.env, 'operate')
        if date_to < date_from:
            raise UserError(_('The end date is before the start date.'))
        config = self.env['tra.lite.config'].get_active_config()
        data = config._request('GET', 'periodic-reports', params={'from': str(date_from), 'to': str(date_to)})
        return self.sudo().create({
            'date_from': date_from,
            'date_to': date_to,
            'receipts_count': int(to_float(pick(data, 'receiptCount', 'totalReceipts', 'totalRct', 'count', 'receipts'))),
            'total_vat': to_float(pick(data, 'totalVat', 'vat', 'vatAmount', 'totalTax')),
            'total_amount': to_float(pick(data, 'totalAmount', 'grandTotal', 'total', 'amount')),
            'raw_json': json.dumps(data, indent=2, ensure_ascii=False, default=str),
            'fetched_by': self.env.uid,
            'fetched_on': fields.Datetime.now(),
        })
