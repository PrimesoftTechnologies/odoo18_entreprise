import json
import logging
from datetime import timedelta

from odoo import models, fields, api, _
from odoo.exceptions import UserError

from .tra_lite_config import check_tralite_access
from .tra_lite_utils import pick, extract_records, to_float

_logger = logging.getLogger(__name__)


class TraLiteZReport(models.Model):
    _name = 'tra.lite.zreport'
    _description = 'TRA Lite Z-Report'
    _rec_name = 'report_number'
    _order = 'report_date desc, id desc'

    company_id = fields.Many2one('res.company', string='Company', readonly=True, index=True)
    efd_serial = fields.Char(string='EFD Serial', readonly=True)
    report_date = fields.Date(string='Report Date', readonly=True, index=True)
    report_number = fields.Char(string='Z Number', readonly=True)
    receipts_count = fields.Integer(string='Receipts', readonly=True)
    subtotal = fields.Float(string='Subtotal', digits=(16, 2), readonly=True)
    vat = fields.Float(string='VAT', digits=(16, 2), readonly=True)
    total = fields.Float(string='Total', digits=(16, 2), readonly=True)
    raw_json = fields.Text(string='Raw Response', readonly=True)
    synced_on = fields.Datetime(string='Synced On', readonly=True)

    @api.model
    def _vals_from_record(self, record, day):
        number = pick(record, 'zNumber', 'znum', 'reportNumber', 'zReportNumber', 'number')
        total = pick(record, 'totalAmount', 'dailyTotalAmount', 'grandTotal', 'total')
        # A record with neither a Z number nor a total is a message such as "no report"
        if number is None and total is None:
            return None
        return {
            'report_date': pick(record, 'reportDate', 'date', 'zDate') or day,
            'report_number': str(number) if number is not None else False,
            'receipts_count': int(to_float(pick(record, 'receiptCount', 'totalReceipts', 'totalRct', 'receipts'))),
            'subtotal': to_float(pick(record, 'subtotal', 'netAmount', 'totalExclTax')),
            'vat': to_float(pick(record, 'vat', 'totalVat', 'vatAmount', 'totalTax')),
            'total': to_float(total),
            'raw_json': json.dumps(record, indent=2, ensure_ascii=False, default=str),
            'synced_on': fields.Datetime.now(),
        }

    @api.model
    def sync_range(self, date_from, date_to, company=None):
        """Fetch the Z-Report of each day in the range for one company's machine. Returns (new, updated)."""
        check_tralite_access(self.env, 'operate')
        if date_to < date_from:
            raise UserError(_('The end date is before the start date.'))
        if (date_to - date_from).days > 31:
            raise UserError(_('Sync at most 32 days at a time.'))
        company = company or self.env.company
        config = self.env['tra.lite.config'].get_active_config(company)
        new = updated = 0
        day = date_from
        while day <= date_to:
            data = config._request('GET', 'zreports', params={'date': str(day)})
            records = extract_records(data) or ([data] if isinstance(data, dict) else [])
            for record in records:
                vals = self._vals_from_record(record, day)
                if not vals:
                    continue
                vals.update({'company_id': company.id, 'efd_serial': config.efd_serial})
                # company_id False: adopt Z-Reports synced before machines were kept apart
                existing = self.sudo().search([('report_date', '=', vals['report_date']),
                                               ('report_number', '=', vals['report_number']),
                                               ('company_id', 'in', [company.id, False])], limit=1)
                if existing:
                    existing.write(vals)
                    updated += 1
                else:
                    self.sudo().create(vals)
                    new += 1
            day += timedelta(days=1)
        return new, updated

    def action_open_print_wizard(self):
        """Open the print wizard with the dates already set to this Z-Report's date."""
        self.ensure_one()
        check_tralite_access(self.env, 'view')
        return {
            'type': 'ir.actions.act_window', 'name': _('Print Z-Report'),
            'res_model': 'tra.lite.zreport.print.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_date_from': self.report_date, 'default_date_to': self.report_date},
        }

    @api.model
    def _cron_sync_recent(self):
        """Keep yesterday's and today's Z-Reports up to date."""
        today = fields.Date.context_today(self)
        configs = self.env['tra.lite.config'].sudo().search([('active', '=', True)])
        for config in configs:  # one machine per company
            try:
                self.sudo().with_company(config.company_id).with_context(tralite_cron=True).sync_range(
                    today - timedelta(days=1), today, company=config.company_id)
            except UserError as e:
                _logger.warning('TRA Lite Z-Report sync stopped for %s: %s', config.company_id.name, e)
