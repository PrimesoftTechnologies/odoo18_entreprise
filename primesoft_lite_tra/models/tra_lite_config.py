import logging
import requests

from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

VIEW_GROUPS = ('account.group_account_readonly', 'account.group_account_invoice')
OPERATE_GROUPS = ('account.group_account_invoice',)
MANAGE_GROUPS = ('account.group_account_manager',)

TAX_CODES = [
    ('A', 'A - Standard 18%'),
    ('B', 'B - Special Rate'),
    ('C', 'C - Zero Rated'),
    ('D', 'D - Special Relief'),
    ('E', 'E - Exempted'),
]
PAYMENT_TYPES = [
    ('CASH', 'Cash'),
    ('CHEQUE', 'Cheque'),
    ('CCARD', 'Credit Card'),
    ('EMONEY', 'E-Money'),
    ('INVOICE', 'Invoice'),
]


def check_tralite_access(env, level='operate'):
    """Raise unless the user may view, operate or manage TRA Lite. Buttons can be called directly."""
    if env.su:
        return
    groups = {'view': VIEW_GROUPS, 'operate': OPERATE_GROUPS, 'manage': MANAGE_GROUPS}[level]
    if not any(env.user.has_group(group) for group in groups):
        raise AccessError(_('You do not have the access rights to do this in TRA Lite.'))


class TraLiteUncertainError(UserError):
    """The request may have reached the provider, but no usable answer came back."""


class TraLiteConfig(models.Model):
    _name = 'tra.lite.config'
    _description = 'Configuration Name'

    name = fields.Char(string='Configuration Name', required=True, default='TRA Lite Configuration')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Company', required=True,
                                 default=lambda self: self.env.company,
                                 help='Each company has its own configuration and its own EFD machine.')
    efd_serial = fields.Char(
        string='EFD Serial Number',
        help='Serial number of the EFD machine of this company. Shown on receipts and Z-Reports.')
    send_efd_serial = fields.Boolean(
        string='Send Serial to Provider',
        help='Add the EFD serial to every receipt request. Turn on only after the provider confirmed '
             'the parameter name, because an unknown field may be rejected.')
    efd_serial_param = fields.Char(
        string='Serial Parameter Name', default='efdSerial',
        help='Name of the field the provider expects for the EFD serial, e.g. efdSerial.')

    api_base_url = fields.Char(string='API Base URL', required=True,
                               default='http://5.161.57.127:9030/api/v1')
    api_username = fields.Char(string='Username', required=True)
    api_password = fields.Char(string='Password', required=True)
    request_timeout = fields.Integer(string='Timeout (seconds)', default=60)

    api_mode = fields.Selection([
        ('invoices', 'Standard: POST /invoices (sales items)'),
        ('generate_invoices', 'Simple: POST /generate-invoices (totals only)'),
    ], string='Receipt Endpoint', default='invoices', required=True,
        help='Which provider endpoint creates the receipt. Ask the provider which one is live.')
    company_tin = fields.Char(
        string='Company TIN',
        help='Your own TIN. Sent as invoice_tin by the Simple endpoint, e.g. 100-985-918.')
    default_payment_type = fields.Selection(PAYMENT_TYPES, string='Default Payment Type',
                                            default='CASH', required=True)
    default_tax_code = fields.Selection(
        TAX_CODES, string='Tax Code for Lines Without Tax',
        help='Sent for invoice lines that carry no tax. Leave empty to refuse such lines.')

    auto_generate_receipt = fields.Boolean(
        string='Generate Receipts Automatically',
        help='Issue the receipt as soon as a customer invoice is confirmed.')
    go_live_date = fields.Date(
        string='Go-Live Date', default=fields.Date.context_today,
        help='Invoices dated before this are not counted as missing a receipt on the dashboard.')

    connection_status = fields.Selection([
        ('not_tested', 'Not Tested'), ('connected', 'Connected'), ('failed', 'Failed'),
    ], string='Connection Status', default='not_tested', readonly=True)
    last_connection = fields.Datetime(string='Last Successful Connection', readonly=True)

    @api.constrains('company_id', 'active')
    def _check_one_config_per_company(self):
        for config in self.filtered('active'):
            others = self.sudo().search_count([('id', '!=', config.id), ('active', '=', True),
                                               ('company_id', '=', config.company_id.id)])
            if others:
                raise UserError(_('Company %s already has an active TRA Lite configuration. '
                                  'Each company has one machine.', config.company_id.name))

    @api.constrains('efd_serial')
    def _check_unique_serial(self):
        for config in self.filtered('efd_serial'):
            serial = config.efd_serial.strip().upper()
            others = self.sudo().with_context(active_test=False).search(
                [('id', '!=', config.id), ('efd_serial', '!=', False)])
            if any((o.efd_serial or '').strip().upper() == serial for o in others):
                raise UserError(_('The EFD serial %s is already used by another configuration.', config.efd_serial))

    @api.model
    def _find_config(self, company=None):
        """The active configuration of a company, or an empty recordset. Never falls back to another company."""
        company = company or self.env.company
        # sudo: invoicing users need the API, but only managers may read the credentials
        return self.sudo().search([('active', '=', True), ('company_id', '=', company.id)], limit=1)

    @api.model
    def get_active_config(self, company=None):
        company = company or self.env.company
        config = self._find_config(company)
        if not config:
            raise UserError(_('No active TRA Lite configuration for company %s. '
                              'Open TRA Lite > Configuration and create one for this company.', company.name))
        return config

    def _request(self, method, endpoint, params=None, payload=None, allow_404=False):
        """Call the provider with Basic Auth and return the parsed JSON.

        POST failures that leave the outcome unknown (timeout, no connection, 5xx, an
        unreadable answer) raise TraLiteUncertainError, so the caller can block a second
        submission. Every other failure raises UserError.
        """
        self.ensure_one()
        is_write = method.upper() == 'POST'
        url = '%s/%s' % (self.api_base_url.rstrip('/'), endpoint.lstrip('/'))
        try:
            resp = requests.request(
                method, url, params=params, json=payload,
                auth=(self.api_username or '', self.api_password or ''),
                headers={'Accept': 'application/json'}, timeout=self.request_timeout or 60)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            if is_write:
                raise TraLiteUncertainError(_('The provider did not answer: %s', e))
            raise UserError(_('Could not reach the provider: %s', e))
        except requests.exceptions.RequestException as e:
            raise UserError(_('Provider request error: %s', e))

        if resp.status_code in (401, 403):
            raise UserError(_('The provider refused the username or password (HTTP %s).', resp.status_code))
        if resp.status_code == 404 and allow_404:
            return None
        if resp.status_code >= 500:
            error = _('Provider error %s: %s', resp.status_code, resp.text[:500])
            raise (TraLiteUncertainError if is_write else UserError)(error)
        if resp.status_code >= 400:
            raise UserError(_('Provider error %s: %s', resp.status_code, resp.text[:500]))
        _logger.debug('TRA Lite %s %s -> %s', method, endpoint, resp.status_code)
        try:
            return resp.json()
        except ValueError:
            error = _('The provider returned an unreadable answer: %s', resp.text[:500])
            raise (TraLiteUncertainError if is_write else UserError)(error)

    def action_test_connection(self):
        """Ask for today's Z-Reports: a light call that proves URL and credentials work."""
        self.ensure_one()
        check_tralite_access(self.env, 'manage')
        try:
            # 404 = server reached and login accepted, but no Z-Report exists yet for today
            self._request('GET', 'zreports', params={'date': str(fields.Date.context_today(self))},
                          allow_404=True)
        except UserError as e:
            self.write({'connection_status': 'failed'})
            raise UserError(_('TRA Lite connection failed: %s', e.args[0]))
        self.write({'connection_status': 'connected', 'last_connection': fields.Datetime.now()})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Connection Successful'),
                       'message': _('The provider accepted the credentials.'),
                       'type': 'success', 'sticky': False},
        }