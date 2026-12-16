from datetime import timedelta, datetime

from odoo import models, fields, api, _
from odoo.exceptions import UserError

from .tra_lite_config import check_tralite_access, TAX_CODES
from .tra_lite_utils import extract_records, pick, to_float


class TraLiteReceipt(models.Model):
    _inherit = 'tra.lite.receipt'

    @api.model
    def get_dashboard_data(self):
        """Everything the dashboard shows from Odoo's own records."""
        check_tralite_access(self.env, 'view')
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        trend_start = today - timedelta(days=13)
        config = self.env['tra.lite.config']._find_config(self.env.company)
        go_live = config.go_live_date or today

        def money(receipts, field):
            # Amounts are in the invoice currency: convert to the company currency
            return sum(getattr(r, field) * (r.exchange_rate or 1.0) for r in receipts)

        success = [('status', '=', 'success')]
        month_receipts = self.search(success + [('receipt_date', '>=', month_start)])
        trend_receipts = self.search(success + [('receipt_date', '>=', trend_start)])
        today_receipts = month_receipts.filtered(lambda r: r.receipt_date == today)

        failed = [('status', '=', 'failed'), ('is_latest', '=', True)]
        pending = [('status', '=', 'pending')]
        missing = [('state', '=', 'posted'), ('move_type', '=', 'out_invoice'),
                   ('invoice_date', '>=', go_live), ('tralite_receipt_id', '=', False)]

        def card(label, value, hint, tone, res_model, domain):
            return {'label': label, 'value': value, 'hint': hint, 'tone': tone,
                    'res_model': res_model, 'domain': domain}

        attention = [
            card(_('Failed Receipts'), self.search_count(failed),
                 _('The provider refused, or could not be reached'), 'danger', 'tra.lite.receipt', failed),
            card(_('Result Unknown'), self.search_count(pending),
                 _('No clear answer, retry is blocked'), 'warning', 'tra.lite.receipt', pending),
            card(_('Invoices Without Receipt'), self.env['account.move'].sudo().search_count(missing),
                 _('Confirmed since go-live, no receipt yet'), 'warning', 'account.move', missing),
        ]
        totals = [
            {'label': _('Receipts Today'), 'value': len(today_receipts), 'money': False},
            {'label': _('Sales Today'), 'value': money(today_receipts, 'total_amount'), 'money': True},
            {'label': _('Sales This Month'), 'value': money(month_receipts, 'total_amount'), 'money': True},
            {'label': _('VAT This Month'), 'value': money(month_receipts, 'total_vat'), 'money': True},
        ]

        trend = []
        for offset in range(14):
            day = trend_start + timedelta(days=offset)
            day_receipts = trend_receipts.filtered(lambda r: r.receipt_date == day)
            trend.append({'date': str(day), 'label': day.strftime('%d %b'), 'count': len(day_receipts),
                          'amount': money(day_receipts, 'total_amount')})
        peak = max(d['amount'] for d in trend) or 1
        for day in trend:
            day['percent'] = round(day['amount'] * 100 / peak)

        labels = dict(TAX_CODES)
        by_code = {}
        for item in self.env['tra.lite.receipt.item'].search([('receipt_id', 'in', month_receipts.ids)]):
            rate = item.receipt_id.exchange_rate or 1.0
            row = by_code.setdefault(item.tax_code, {'label': labels.get(item.tax_code, _('Unknown')),
                                                     'amount': 0.0, 'tax': 0.0})
            row['amount'] += item.amount * rate
            row['tax'] += item.tax * rate

        issues = self.search(['|', ('status', '=', 'pending'),
                              '&', ('status', '=', 'failed'), ('is_latest', '=', True)],
                             order='id desc', limit=10)
        zreport = self.env['tra.lite.zreport'].search([], limit=1)
        periodic = self.env['tra.lite.periodic.report'].search([], limit=1)
        last_connection = config.last_connection and fields.Datetime.context_timestamp(
            self, config.last_connection).strftime('%Y-%m-%d %H:%M')

        return {
            'can_operate': self.env.user.has_group('account.group_account_invoice'),
            'attention': attention,
            'totals': totals,
            'trend': trend,
            'tax_codes': list(by_code.values()),
            'issues': [{
                'id': r.id, 'invoice': r.trader_invoice_no or '', 'receipt_number': r.receipt_number or '',
                'problem': _('Result unknown') if r.status == 'pending' else _('Failed'),
                'message': (r.error_message or '')[:160],
            } for r in issues],
            'connection': {
                'configured': bool(config),
                'status': config.connection_status or 'not_tested',
                'last_connection': last_connection or '',
                'mode': dict(config._fields['api_mode'].selection).get(config.api_mode, '') if config else '',
                'auto': config.auto_generate_receipt,
                'go_live': str(go_live),
                'url': config.api_base_url or '',
            },
            'zreport': {
                'number': zreport.report_number or '', 'date': str(zreport.report_date or ''),
                'total': zreport.total, 'vat': zreport.vat,
            },
            'periodic': {
                'range': ('%s → %s' % (periodic.date_from, periodic.date_to)) if periodic else '',
                'total': periodic.total_amount, 'vat': periodic.total_vat,
            },
        }

    @api.model
    def get_dashboard_api_totals(self):
        """Live figures from the provider's GET /invoices, loaded apart so a slow API cannot block the page."""
        check_tralite_access(self.env, 'view')
        try:
            data = self.env['tra.lite.config'].get_active_config()._request('GET', 'invoices')
        except UserError as e:
            return {'error': str(e)}
        rows = extract_records(data)
        today = fields.Date.context_today(self)
        month_prefix = today.strftime('%Y-%m')
        today_count = month_count = 0
        month_amount = 0.0
        for row in rows:
            stamp = str(pick(row, 'dateTime', 'receiptDate', 'invoiceDate', 'createdAt', 'date') or '')[:10]
            if not stamp:
                continue
            stamp = stamp.replace('_', '-').replace('/', '-')
            if stamp == str(today):
                today_count += 1
            if stamp.startswith(month_prefix):
                month_count += 1
                month_amount += to_float(pick(row, 'totalAmount', 'grandTotal', 'amount'))
        return {'count': len(rows), 'today_count': today_count,
                'month_count': month_count, 'month_amount': month_amount}

    @api.model
    def action_dashboard_sync(self):
        """Resolve unknown receipts and refresh today's Z-Reports."""
        check_tralite_access(self.env, 'operate')
        self._cron_check_pending()
        try:
            self.env['tra.lite.zreport'].sync_range(fields.Date.context_today(self) - timedelta(days=1),
                                                    fields.Date.context_today(self))
        except UserError as e:
            return {'error': str(e)}
        return {}
