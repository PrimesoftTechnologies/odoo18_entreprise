import base64
import json
import logging
from io import BytesIO

import qrcode

from odoo import models, fields, api, _
from odoo.exceptions import UserError

from .tra_lite_config import TAX_CODES, PAYMENT_TYPES, TraLiteUncertainError, check_tralite_access
from .tra_lite_utils import pick, extract_records, outcome, to_float

_logger = logging.getLogger(__name__)

ID_TYPES = {
    '1': 'TIN', '2': 'Driving License', '3': 'Voters Number',
    '4': 'Passport', '5': 'NIDA', '6': 'Telephone',
}

# Where to look for each value in the provider's answer. Case and underscores are ignored.
KEYS_RECEIPT_NUMBER = (
    'receiptNumber', 'receiptNo', 'receiptNum', 'rctNum', 'rctNo',
    'receipt_number', 'rct_num', 'fiscalReceiptNumber', 'fiscalCode',
)
KEYS_VERIFICATION = (
    'receipVerificationNo', 'receiptVerificationNo', 'verificationCode', 'verifyCode',
    'rctVerificationCode', 'rctVerifyCode', 'rctVerifyNo',
    'verification_code', 'verify_code', 'traVerificationCode', 'traCode',
)
KEYS_LINK = (
    'invoiceVerificationUrl', 'verificationUrl', 'verifyUrl', 'verificationLink',
    'verifLink', 'qrUrl', 'qrCodeUrl', 'verify_link', 'verification_url', 'link', 'url',
)
KEYS_QR = ('qrCode', 'qr', 'qrImage', 'qrBase64', 'qr_code', 'qr_image')
KEYS_REMOTE_ID = ('id', 'invoiceId', 'uuid', 'receiptId', 'remote_id')
KEYS_MESSAGE = ('message', 'error', 'errorMessage', 'description', 'detail', 'error_message')
NESTED_CONTAINERS = ('data', 'result', 'receipt', 'payload', 'response', 'invoice')


class TraLiteReceipt(models.Model):
    _name = 'tra.lite.receipt'
    _description = 'TRA Lite Receipt'
    _rec_name = 'trader_invoice_no'
    _order = 'id desc'

    move_id = fields.Many2one('account.move', string='Invoice', ondelete='set null', index=True, readonly=True)
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company,
                                 readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    exchange_rate = fields.Float(string='Exchange Rate', digits=(16, 6), default=1.0, readonly=True)
    is_latest = fields.Boolean(
        string='Latest Attempt', default=True, readonly=True, index=True,
        help='False once a newer receipt was issued for the same invoice.')
    replaced_receipt_id = fields.Many2one(
        'tra.lite.receipt', string='Replaced Receipt', readonly=True, ondelete='set null',
        help='Previous receipt that was replaced by this attempt.')
    replacement_receipt_id = fields.Many2one(
        'tra.lite.receipt', string='Correct / Replacement Receipt', readonly=True, ondelete='set null',
        help='Newer receipt that replaced this receipt.')
    is_replaced = fields.Boolean(
        string='Is Replaced', compute='_compute_replacement_info', store=True, readonly=True)
    replacement_mode = fields.Selection([
        ('same_document', 'Issue a new receipt for the same document (-R reference)'),
        ('other_document', 'The correct receipt is already issued on another document'),
    ], string='Replacement Mode', readonly=True)
    replacement_reason = fields.Char(string='Replacement Reason', readonly=True)
    replacement_explanation = fields.Text(string='Replacement Explanation', readonly=True)
    replaced_by_user_id = fields.Many2one('res.users', string='Replaced By', readonly=True)
    replaced_at = fields.Datetime(string='Replaced On', readonly=True)

    efd_serial = fields.Char(string='EFD Serial', readonly=True)
    trader_invoice_no = fields.Char(string='Trader Invoice No.', readonly=True, index=True)
    endpoint = fields.Char(string='Endpoint Used', readonly=True)
    status = fields.Selection([
        ('pending', 'Result Unknown'),
        ('success', 'Success'),
        ('failed', 'Failed'),
        ('replaced', 'Replaced'),
    ], string='Status', default='pending', readonly=True, index=True)
    error_message = fields.Text(string='Error Message', readonly=True)

    # Provider data
    remote_id = fields.Char(string='Provider ID', readonly=True)
    receipt_number = fields.Char(string='Receipt Number', readonly=True)
    verification_code = fields.Char(string='Verification Code', readonly=True)
    verify_link = fields.Char(string='Verification Link', readonly=True)
    qr_code_image = fields.Binary(string='QR Code', readonly=True, attachment=True)
    receipt_date = fields.Date(string='Receipt Date', readonly=True, index=True)
    receipt_datetime = fields.Char(string='Receipt Date/Time Sent', readonly=True)

    # Amounts, in the invoice currency
    total_amount = fields.Float(string='Total (incl. VAT)', digits=(16, 2), readonly=True)
    total_vat = fields.Float(string='Total VAT', digits=(16, 2), readonly=True)

    # Customer and payment as sent
    payment_type = fields.Selection(PAYMENT_TYPES, string='Payment Type', readonly=True)
    customer_name = fields.Char(string='Customer', readonly=True)
    customer_id_type = fields.Char(string='ID Type', readonly=True)
    customer_id = fields.Char(string='ID Number', readonly=True)
    customer_phone = fields.Char(string='Phone', readonly=True)

    item_ids = fields.One2many('tra.lite.receipt.item', 'receipt_id', string='Items', readonly=True)

    request_payload = fields.Text(string='Request Sent', readonly=True)
    response_raw = fields.Text(string='Response (Raw)', readonly=True)

    @api.depends('status', 'is_latest', 'replacement_receipt_id')
    def _compute_replacement_info(self):
        for rec in self:
            rec.is_replaced = bool(
                rec.status == 'replaced'
                or rec.replacement_receipt_id
                or (not rec.is_latest and rec.status == 'success')
            )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            if rec.move_id:
                previous = self.sudo().search([
                    ('move_id', '=', rec.move_id.id),
                    ('id', '!=', rec.id),
                    ('is_latest', '=', True),
                ])
                if previous:
                    previous_vals = {'is_latest': False}
                    for prev in previous:
                        if not prev.replacement_receipt_id:
                            prev.write({'is_latest': False, 'replacement_receipt_id': rec.id})
                        else:
                            prev.write(previous_vals)
                    if not rec.replaced_receipt_id:
                        rec.replaced_receipt_id = previous.sorted('id', reverse=True)[0].id
        return records

    # ── Response handling ────────────────────────────────────────────────────
    @api.model
    def _pick_from_payload(self, data, *keys):
        """Look up keys in `data` and common nested wrappers if present."""
        val = pick(data, *keys)
        if val not in (None, '', False):
            return val
        if isinstance(data, dict):
            for wrapper in NESTED_CONTAINERS:
                sub = data.get(wrapper)
                if isinstance(sub, dict):
                    val = pick(sub, *keys)
                    if val not in (None, '', False):
                        return val
        return None

    @api.model
    def _qr_image_from(self, link, qr_value):
        """Return (image, link). The provider may send a URL, a base64 image, or nothing."""
        data_to_encode = link
        if isinstance(qr_value, str) and qr_value:
            if qr_value.startswith('http'):
                link = link or qr_value
                data_to_encode = link
            elif qr_value.startswith('data:image'):
                return qr_value.split(',', 1)[-1].encode(), link
            elif len(qr_value) > 400:  # long enough to be a base64 image
                return qr_value.encode(), link
            else:
                data_to_encode = qr_value
        if not data_to_encode:
            return False, link
        try:
            qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L,
                               box_size=6, border=2)
            qr.add_data(data_to_encode)
            qr.make(fit=True)
            buffer = BytesIO()
            qr.make_image(fill_color='black', back_color='white').save(buffer, format='PNG')
            return base64.b64encode(buffer.getvalue()), link
        except Exception as e:  # noqa: BLE001 - a missing QR must never block the receipt
            _logger.warning('TRA Lite QR generation failed: %s', e)
            return False, link

    @api.model
    def _parse_response(self, data):
        """Read an issue or lookup answer into receipt values.

        Success when the answer says so, or when it carries a receipt number or
        verification code. An answer that says neither way stays 'pending' so the
        invoice cannot be sent twice before someone checks.
        """
        receipt_number = self._pick_from_payload(data, *KEYS_RECEIPT_NUMBER)
        verification = self._pick_from_payload(data, *KEYS_VERIFICATION)
        explicit = outcome(data)
        message = self._pick_from_payload(data, *KEYS_MESSAGE)
        if explicit is False:
            status = 'failed'
        elif explicit is True or receipt_number or verification:
            status = 'success'
        else:
            status = 'pending'

        link = self._pick_from_payload(data, *KEYS_LINK)
        link = link.strip() if isinstance(link, str) and link.strip() else False
        qr_value = self._pick_from_payload(data, *KEYS_QR)
        qr_image, link = self._qr_image_from(link, qr_value)
        remote_id = self._pick_from_payload(data, *KEYS_REMOTE_ID)
        vals = {
            'status': status,
            'remote_id': str(remote_id) if remote_id not in (None, False) else False,
            'receipt_number': str(receipt_number) if receipt_number not in (None, False) else False,
            'verification_code': str(verification) if verification not in (None, False) else False,
            'verify_link': link,
            'qr_code_image': qr_image,
            'response_raw': json.dumps(data, indent=2, ensure_ascii=False, default=str),
            'error_message': False,
        }
        if status == 'failed':
            vals['error_message'] = str(message or data)[:2000]
        elif status == 'pending':
            vals['error_message'] = _(
                'The provider answered, but the answer has no receipt number and no clear status. '
                'Check the raw response, then use Check Status.')
        return vals

    # ── Actions ──────────────────────────────────────────────────────────────
    def _lookup_remote(self, config):
        """Find this receipt at the provider and return its answer, or None when absent."""
        self.ensure_one()
        for ref in filter(None, [self.remote_id, self.trader_invoice_no]):
            data = config._request('GET', 'invoices/%s' % ref, allow_404=True)
            if data not in (None, [], {}) and not isinstance(data, list):
                if (self._pick_from_payload(data, *KEYS_RECEIPT_NUMBER, *KEYS_VERIFICATION)
                        or outcome(data) is not None):
                    return data
        # Fall back to the invoice list, matched on our reference
        for row in extract_records(config._request('GET', 'invoices')):
            if str(self._pick_from_payload(row, 'traderInvoiceNo', 'invoice_number', 'invoiceNo') or '') == self.trader_invoice_no:
                return row
        return None

    def action_check_status(self):
        """Ask the provider whether this receipt exists, for receipts with an unknown result."""
        check_tralite_access(self.env, 'operate')
        self = self.sudo()
        notification = (_('No Receipts Checked'), _('No pending receipt was checked.'), 'info')
        for receipt in self:
            config = self.env['tra.lite.config'].get_active_config(receipt.company_id)
            data = receipt._lookup_remote(config)
            if data is None:
                notification = (_('Receipt Not Found'),
                                _('The provider has no receipt for %s. If you are sure, a manager can use '
                                  'Mark as Failed to allow a new attempt.', receipt.trader_invoice_no),
                                'warning')
                continue
            vals = self._parse_response(data)
            if vals['status'] == 'pending':
                notification = (_('Still Unknown'), _('The provider answered without a clear result. '
                                                      'See the raw response.'), 'warning')
                vals.pop('error_message', None)
            else:
                notification = (_('Receipt Found') if vals['status'] == 'success' else _('Receipt Rejected'),
                                vals.get('receipt_number') or vals.get('error_message') or '',
                                'success' if vals['status'] == 'success' else 'danger')
            vals = {k: v for k, v in vals.items() if v not in (False, None) or k in ('error_message',)}
            receipt.write(vals)
        title, message, kind = notification
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': title, 'message': message, 'type': kind, 'sticky': kind != 'success',
                       'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }

    def action_print_receipt(self):
        """Open the PDF of this receipt. The report is looked up at click time, not at module load."""
        check_tralite_access(self.env, 'view')
        return self.env.ref('primesoft_lite_tra.action_report_tra_lite_receipt').report_action(self)

    def action_print_justification(self):
        """Open the TRA receipt replacement justification PDF report."""
        self.ensure_one()
        check_tralite_access(self.env, 'view')
        return self.env.ref('primesoft_lite_tra.action_report_tra_lite_justification').report_action(self)

    def action_verify_tra_portal(self):
        """Open the TRA verification link or TRA verification portal in a new tab."""
        self.ensure_one()
        check_tralite_access(self.env, 'view')
        url = (self.verify_link or '').strip()
        if not url and self.verification_code:
            url = f'https://verify.tra.go.tz/{self.verification_code.strip()}'
        if not url:
            url = 'https://verify.tra.go.tz/'
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    def action_mark_failed(self):
        """Release the invoice for a new attempt after a person checked the provider's portal."""
        check_tralite_access(self.env, 'manage')
        self.sudo().filtered(lambda r: r.status == 'pending').write(
            {'status': 'failed', 'error_message': _('Marked as failed by %s.', self.env.user.name)})

    def action_replace_receipt(self):
        """Supersede an erroneous receipt and issue a replacement TRA receipt from its invoice."""
        self.ensure_one()
        check_tralite_access(self.env, 'manage')
        receipt = self.sudo()
        move = receipt.move_id
        if not move:
            raise UserError(_('This receipt is not linked to an invoice and cannot be replaced automatically.'))
        if move.state != 'posted':
            raise UserError(_('Invoice %s must be posted before issuing a replacement receipt.', move.name))

        previous_receipts = self.sudo().search([('move_id', '=', move.id)])
        previous_receipts.write({'is_latest': False})
        if receipt.status == 'pending':
            receipt.write({
                'status': 'failed',
                'error_message': _('Superseded by replacement attempt by %s.', self.env.user.name),
            })

        result = move.with_context(tralite_replace_receipt_id=receipt.id).action_tralite_generate()
        newest = self.sudo().search([('move_id', '=', move.id)], order='id desc', limit=1)
        if newest and newest.id != receipt.id:
            newest.write({'replaced_receipt_id': receipt.id, 'is_latest': True})
            receipt.write({'replacement_receipt_id': newest.id, 'status': 'replaced'})
            return {
                'type': 'ir.actions.act_window',
                'name': _('Replacement TRA Receipt'),
                'res_model': 'tra.lite.receipt',
                'res_id': newest.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return result

    @api.model
    def _cron_check_pending(self, limit=30):
        """Resolve receipts whose result was unknown for more than 15 minutes."""
        cutoff = fields.Datetime.subtract(fields.Datetime.now(), minutes=15)
        pending = self.search([('status', '=', 'pending'), ('create_date', '<=', cutoff)], limit=limit)
        stopped = set()  # companies whose provider failed: skip their other receipts this run
        for receipt in pending:
            if receipt.company_id.id in stopped:
                continue
            try:
                config = self.env['tra.lite.config'].get_active_config(receipt.company_id)
                data = receipt._lookup_remote(config)
                if data is not None:
                    vals = self._parse_response(data)
                    if vals['status'] != 'pending':
                        receipt.write({k: v for k, v in vals.items() if v not in (False, None)
                                       or k == 'error_message'})
            except UserError as e:
                _logger.warning('TRA Lite pending check stopped for %s: %s', receipt.company_id.name, e)
                stopped.add(receipt.company_id.id)


class TraLiteReceiptItem(models.Model):
    _name = 'tra.lite.receipt.item'
    _description = 'TRA Lite Receipt Item'
    _order = 'id'

    receipt_id = fields.Many2one('tra.lite.receipt', required=True, ondelete='cascade', index=True)
    name = fields.Char(string='Description', readonly=True)
    qty = fields.Float(string='Quantity', digits=(16, 3), readonly=True)
    unit_price = fields.Float(string='Unit Price', digits=(16, 2), readonly=True)
    discount = fields.Float(string='Discount', digits=(16, 2), readonly=True)
    amount = fields.Float(string='Amount', digits=(16, 2), readonly=True)
    net = fields.Float(string='Net', digits=(16, 2), readonly=True)
    tax = fields.Float(string='VAT', digits=(16, 2), readonly=True)
    tax_code = fields.Selection(TAX_CODES, string='Tax Code', readonly=True)