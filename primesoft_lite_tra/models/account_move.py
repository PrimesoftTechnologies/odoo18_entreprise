import json
import logging

from odoo import models, fields, api, _
from odoo.exceptions import UserError
from odoo.tools import float_is_zero
from odoo.tools.misc import formatLang

from .tra_lite_config import TraLiteUncertainError, check_tralite_access
from .tra_lite_utils import clean_text, normalize_phone, format_tin

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = 'account.move'

    tralite_receipt_id = fields.Many2one('tra.lite.receipt', string='TRA Receipt', readonly=True, copy=False)
    tralite_status = fields.Selection(related='tralite_receipt_id.status', string='TRA Status',
                                      store=True, readonly=True)
    tralite_receipt_number = fields.Char(related='tralite_receipt_id.receipt_number', string='TRA Receipt No.',
                                         store=True, readonly=True)
    tralite_verification_code = fields.Char(related='tralite_receipt_id.verification_code',
                                            string='TRA Verification Code', readonly=True)
    tralite_verify_link = fields.Char(related='tralite_receipt_id.verify_link',
                                      string='TRA Verification Link', readonly=True)
    tralite_qr_code = fields.Binary(related='tralite_receipt_id.qr_code_image', string='TRA QR Code', readonly=True)
    tralite_payment_type = fields.Selection(
        [('CASH', 'Cash'), ('CHEQUE', 'Cheque'), ('CCARD', 'Credit Card'), ('EMONEY', 'E-Money'),
         ('INVOICE', 'Invoice')], string='TRA Payment Type', copy=False,
        help='Empty means the default payment type of the TRA Lite settings.')
    tralite_can_generate = fields.Boolean(compute='_compute_tralite_can_generate')

    @api.depends('state', 'move_type', 'tralite_status')
    def _compute_tralite_can_generate(self):
        for move in self:
            move.tralite_can_generate = (
                move.state == 'posted' and move.move_type == 'out_invoice'
                and move.tralite_status not in ('success', 'pending'))

    # ── Building what is sent ────────────────────────────────────────────────
    def _tralite_ref(self):
        """The invoice number as the provider's URLs need it: no slashes."""
        self.ensure_one()
        # The provider returns the OLD receipt when a reference is repeated. Invoice numbers can be
        # reused (deleted invoice, reset sequence), so add the database id, which is not reused.
        base = '%s-%s' % ((self.name or '').replace('/', '-'), self.id)
        Receipt = self.env['tra.lite.receipt'].sudo()
        ref, number = base, 0
        while Receipt.search_count([('company_id', '=', self.company_id.id),
                                    ('trader_invoice_no', '=', ref),
                                    ('status', '!=', 'failed')]):
            number += 1
            ref = '%s-R%s' % (base, number)
        return ref

    def _tralite_lines(self):
        """Receipt items: gross amounts (tax included), one tax letter per line."""
        self.ensure_one()
        items = []
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == 'product'):
            amount = round(line.price_total, 2)
            if float_is_zero(amount, precision_digits=2):
                continue  # free items carry no value to report
            label = line.name or line.product_id.display_name or _('Item')
            if amount < 0:
                raise UserError(_('Line "%s" is negative. The API has no discount or credit lines: '
                                  'apply the discount on the item line itself.', label))
            items.append({
                'name': clean_text(label.splitlines()[0] if label else '', 'Item')[:100],
                'qty': line.quantity or 1.0,
                'amount': amount,
                'net': round(line.price_subtotal, 2),
                'tax_code': line.tax_ids._tralite_item_code(label),
            })
        if not items:
            raise UserError(_('%s has no lines with a value to send.', self.name))
        # Put any rounding difference on the largest item so the lines add up to the total
        difference = round(round(self.amount_total, 2) - sum(i['amount'] for i in items), 2)
        if difference:
            max(items, key=lambda i: i['amount'])['amount'] = round(
                max(items, key=lambda i: i['amount'])['amount'] + difference, 2)
        for item in items:
            item['unit_price'] = round(item['amount'] / item['qty'], 2)
            item['tax'] = round(item['amount'] - item['net'], 2)
            item['discount'] = 0.0
        return items

    def _tralite_customer(self):
        """(id type, id, name, phone). A TIN when there is one, else the telephone number."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        phone = normalize_phone(self.partner_id.mobile or self.partner_id.phone
                                or partner.mobile or partner.phone)
        tin = self.partner_id._tralite_get_tin() if self.partner_id else ''
        if tin:
            id_type, id_number = '1', tin
        elif phone:
            id_type, id_number = '6', phone
        else:
            raise UserError(_('Customer %s has no TIN and no phone number. Enter one of them on the customer.',
                              partner.name or ''))
        return id_type, id_number, clean_text(partner.name, 'Customer'), phone

    def _tralite_build(self, config):
        """Return (payload, receipt values) for this invoice, or raise UserError."""
        self.ensure_one()
        items = self._tralite_lines()
        id_type, id_number, cust_name, phone = self._tralite_customer()
        ref = self._tralite_ref()
        payment = self.tralite_payment_type or config.default_payment_type
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        total = round(sum(i['amount'] for i in items), 2)
        vat = round(sum(i['tax'] for i in items), 2)
        company_currency = self.company_id.currency_id
        rate = 1.0
        if self.currency_id != company_currency and self.amount_total:
            rate = round(abs(self.amount_total_signed / self.amount_total), 6)

        if config.api_mode == 'invoices':
            payload = {
                'traderInvoiceNo': ref,
                'totalAmount': total,
                'paymentType': payment,
                'custIdType': id_type,
                'custId': id_number,
                'custName': cust_name,
                'custPhone': phone,
                'currency': self.currency_id.name,
                'exchangeRate': rate,
                'dateTime': now.strftime('%Y-%m-%d %H:%M:%S'),
                'salesItems': [{
                    'name': i['name'], 'qty': i['qty'], 'unitPrice': i['unit_price'],
                    'amount': i['amount'], 'discount': i['discount'], 'taxCode': i['tax_code'],
                } for i in items],
            }
        else:
            if not config.company_tin:
                raise UserError(_('Set the Company TIN in the TRA Lite settings: the Simple endpoint needs it.'))
            partner = self.partner_id.commercial_partner_id
            invoice_date = self.invoice_date or now.date()
            payload = {
                'invoice_date': invoice_date.strftime('%d_%m_%Y'),
                'invoice_number': ref,
                'invoice_tin': format_tin(config.company_tin),
                'customer_name': cust_name,
                'customer_tin': format_tin(id_number) if id_type == '1' else '',
                'customer_phone': phone,
                'customer_vrn': partner.tralite_vrn or '',
                'passport_id': '',
                'driving_lic': '',
                'customer_nid': '',
                'vat_amount': '%.2f' % vat,
                'gross_amount': '%.2f' % round(total - vat, 2),
                'grand_total': '%.2f' % total,
            }

        if config.send_efd_serial and config.efd_serial:
            payload[config.efd_serial_param or 'efdSerial'] = config.efd_serial

        replaced_id = self.env.context.get('tralite_replace_receipt_id')
        values = {
            'move_id': self.id,
            'company_id': self.company_id.id,
            'efd_serial': config.efd_serial,
            'currency_id': self.currency_id.id,
            'exchange_rate': rate,
            'trader_invoice_no': ref,
            'endpoint': 'invoices' if config.api_mode == 'invoices' else 'generate-invoices',
            'receipt_date': now.date(),
            'receipt_datetime': now.strftime('%Y-%m-%d %H:%M:%S'),
            'total_amount': total,
            'total_vat': vat,
            'payment_type': payment,
            'customer_name': cust_name,
            'customer_id_type': {'1': 'TIN', '6': 'Telephone'}[id_type],
            'customer_id': id_number,
            'customer_phone': phone,
            'replaced_receipt_id': replaced_id or False,
            'request_payload': json.dumps(payload, indent=2, ensure_ascii=False),
            'item_ids': [(0, 0, {
                'name': i['name'], 'qty': i['qty'], 'unit_price': i['unit_price'],
                'discount': i['discount'], 'amount': i['amount'], 'net': i['net'],
                'tax': i['tax'], 'tax_code': i['tax_code'],
            }) for i in items],
        }
        return payload, values

    # ── Issuing ──────────────────────────────────────────────────────────────
    def _tralite_check_allowed(self, is_replacement=False):
        self.ensure_one()
        check_tralite_access(self.env, 'manage' if is_replacement else 'operate')
        if self.move_type == 'out_refund':
            raise UserError(_('The API has no credit note support. Credit notes cannot be sent.'))
        if self.move_type != 'out_invoice':
            raise UserError(_('TRA receipts can only be generated for customer invoices.'))
        if self.state != 'posted':
            raise UserError(_('Confirm the invoice before generating a TRA receipt.'))
        if not is_replacement:
            if self.tralite_status == 'success':
                raise UserError(_('Invoice %s already has TRA receipt #%s.', self.name, self.tralite_receipt_number))
            if self.tralite_status == 'pending':
                raise UserError(_('The last attempt for %s has an unknown result. Use Check TRA Status first.', self.name))

    def _tralite_issue_receipt(self):
        """Send the invoice and record the outcome, whatever it is. Returns the receipt."""
        self.ensure_one()
        config = self.env['tra.lite.config'].get_active_config(self.company_id)
        Receipt = self.env['tra.lite.receipt'].sudo()
        replaced_ctx_id = self.env.context.get('tralite_replace_receipt_id')
        payload, values = self._tralite_build(config)
        try:
            _logger.info('TRA Lite: sending invoice %s to /%s', self.name, values['endpoint'])
            response = config._request('POST', values['endpoint'], payload=payload)
        except TraLiteUncertainError as e:
            # The provider may have accepted it: block retries until the status was checked
            values.update({'status': 'pending', 'error_message': str(e)})
        except UserError as e:
            values.update({'status': 'failed', 'error_message': str(e)})
        else:
            values.update(Receipt._parse_response(response))

        # Never attach another invoice's fiscal receipt to this one
        code = values.get('verification_code')
        if code and Receipt.search_count([('verification_code', '=', code), ('move_id', '!=', self.id),
                                          ('company_id', '=', self.company_id.id)]):
            values.update({
                'status': 'failed',
                'error_message': _('The provider returned the receipt of another invoice (code %s).', code),
                'verification_code': False, 'receipt_number': False, 'remote_id': False,
                'verify_link': False, 'qr_code_image': False,
            })

        previous_receipts = Receipt.search([('move_id', '=', self.id), ('is_latest', '=', True)])
        receipt = Receipt.create(values)
        if previous_receipts:
            previous_receipts.write({'is_latest': False})

        # Link any replaced receipt for this invoice so justification reports show the replacement
        replaced_targets = Receipt.search([
            ('move_id', '=', self.id),
            ('id', '!=', receipt.id),
            '|',
            ('id', '=', replaced_ctx_id or 0),
            '&',
            ('status', '=', 'replaced'),
            ('replacement_receipt_id', '=', False),
        ])
        if replaced_targets:
            replaced_targets.write({'replacement_receipt_id': receipt.id, 'is_latest': False})

        self.sudo().tralite_receipt_id = receipt
        return receipt

    def _tralite_receipt_snapshot(self, receipt):
        """Everything the animated receipt popup shows, ready to display (already formatted)."""
        self.ensure_one()
        receipt = receipt.sudo()
        company = receipt.company_id or self.company_id
        currency = receipt.currency_id or self.currency_id
        config = self.env['tra.lite.config'].get_active_config(company)

        def money(amount):
            return formatLang(self.env, amount or 0.0, currency_obj=currency)

        qty_fmt = lambda q: str(int(q)) if float(q).is_integer() else ('%.3f' % q).rstrip('0').rstrip('.')
        header_lines = [
            company.street, company.city,
            company.phone and _('Tel: %s', company.phone),
            (config.company_tin or company.vat) and _('TIN: %s', config.company_tin or company.vat),
            company.email,
        ]
        items = receipt.item_ids
        qty_total = sum(items.mapped('qty'))
        qr = receipt.qr_code_image
        if isinstance(qr, bytes):
            qr = qr.decode()
        return {
            'receiptId': receipt.id,
            'companyName': company.name or '',
            'logoUrl': '/web/image?model=res.company&id=%s&field=logo' % company.id,
            'headerLines': [h for h in header_lines if h],
            'efdSerial': receipt.efd_serial or '',
            'receiptNumber': receipt.receipt_number or '',
            'verificationCode': receipt.verification_code or '',
            'invoiceRef': receipt.trader_invoice_no or self.name or '',
            'date': receipt.receipt_datetime or '',
            'customer': receipt.customer_name or '',
            'customerId': ('%s: %s' % (receipt.customer_id_type, receipt.customer_id)) if receipt.customer_id else '',
            'payment': dict(receipt._fields['payment_type'].selection).get(receipt.payment_type, '') or '',
            'lines': [{
                'name': i.name or '',
                'qty': qty_fmt(i.qty),
                'unit': money(i.unit_price),
                'total': money(i.amount),
                'code': i.tax_code or '',
            } for i in items],
            'itemsLabel': _('%s items', qty_fmt(qty_total)) if qty_total != 1 else _('1 item'),
            'untaxedStr': money((receipt.total_amount or 0.0) - (receipt.total_vat or 0.0)),
            'vatStr': money(receipt.total_vat),
            'totalStr': money(receipt.total_amount),
            'verifyLink': receipt.verify_link or '',
            'qr': ('data:image/png;base64,%s' % qr) if qr else '',
        }

    def _tralite_notification(self, receipt, next_action=None):
        next_action = next_action or {'type': 'ir.actions.client', 'tag': 'soft_reload'}
        if receipt.status == 'success':
            # Success: only the animated receipt card is shown (no separate pop-in), then `next_action`
            try:
                return {
                    'type': 'ir.actions.client', 'tag': 'tra_lite_show_receipt',
                    'params': {'snapshot': self._tralite_receipt_snapshot(receipt), 'next': next_action},
                }
            except Exception as e:  # noqa: BLE001 - the card is cosmetic, never break issuing; fall back to the pop-in
                _logger.warning('TRA Lite receipt card skipped for %s: %s', self.name, e)
            title, message, kind = (_('TRA Receipt Generated'),
                                    _('Receipt #%s generated.', receipt.receipt_number or receipt.trader_invoice_no),
                                    'success')
        elif receipt.status == 'pending':
            title, message, kind = (_('Result Unknown'),
                                    _('The provider may have accepted this invoice. Use Check TRA Status before '
                                      'trying again. %s', receipt.error_message or ''), 'warning')
        else:
            title, message, kind = _('TRA Receipt Failed'), receipt.error_message or '', 'danger'
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': title, 'message': message, 'type': kind, 'sticky': kind != 'success',
                       'next': next_action},
        }

    def action_tralite_generate(self):
        self.ensure_one()
        is_replacement = bool(self.env.context.get('tralite_replace_receipt_id'))
        self._tralite_check_allowed(is_replacement=is_replacement)
        return self._tralite_notification(self._tralite_issue_receipt())

    def action_tralite_open_confirm(self):
        """Generate TRA Receipt button: show the details first, the receipt is sent on confirmation."""
        self.ensure_one()
        self._tralite_check_allowed()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Confirm TRA Receipt for %s', self.name),
            'res_model': 'tra.lite.receipt.confirm.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'active_model': 'account.move', 'active_id': self.id, 'active_ids': self.ids},
        }

    def action_tralite_replace_receipt(self):
        self.ensure_one()
        if not self.tralite_receipt_id:
            return self.action_tralite_generate()
        return self.tralite_receipt_id.action_replace_receipt()

    def action_tralite_check_status(self):
        self.ensure_one()
        check_tralite_access(self.env, 'operate')
        if not self.tralite_receipt_id or self.tralite_status != 'pending':
            raise UserError(_('This invoice has no receipt with an unknown result.'))
        return self.tralite_receipt_id.action_check_status()

    def action_tralite_open_receipt(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'tra.lite.receipt',
                'res_id': self.tralite_receipt_id.id, 'view_mode': 'form'}

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        Config = self.env['tra.lite.config']
        # Each invoice follows the configuration of its own company, not the one on screen
        moves = posted.filtered(lambda m: m.move_type == 'out_invoice'
                                and m.tralite_status not in ('success', 'pending')
                                and Config._find_config(m.company_id).auto_generate_receipt)
        if moves:
            # Issue after commit: a fiscal receipt cannot be undone if the posting rolls back
            move_ids, uid, context = moves.ids, self.env.uid, dict(self.env.context)
            registry = self.env.registry

            @self.env.cr.postcommit.add
            def _issue_receipts():
                with registry.cursor() as cr:
                    env = api.Environment(cr, uid, context)
                    for move in env['account.move'].browse(move_ids):
                        try:
                            if move.tralite_status not in ('success', 'pending'):
                                move._tralite_issue_receipt()
                            cr.commit()
                        except Exception as e:  # noqa: BLE001 - one bad invoice must not stop the rest
                            cr.rollback()
                            _logger.warning('TRA Lite auto receipt failed for %s: %s', move.name, e)
        return posted