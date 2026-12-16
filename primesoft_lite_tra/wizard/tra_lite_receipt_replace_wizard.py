import re

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..models.tra_lite_config import check_tralite_access


class TraLiteReceiptReplaceWizard(models.TransientModel):
    _name = 'tra.lite.receipt.replace.wizard'
    _description = 'Replace TRA Lite Receipt Wizard'

    receipt_id = fields.Many2one('tra.lite.receipt', string='Receipt', required=True, readonly=True)
    dialog_title = fields.Char(string='Dialog Title', readonly=True)

    # WRONG RECEIPT summary
    receipt_number = fields.Char(string='Receipt Number', readonly=True)
    receipt_date = fields.Date(string='Receipt Date', readonly=True)
    customer_name = fields.Char(string='Customer Name', readonly=True)
    total_incl_tax = fields.Float(string='Total Incl. Tax', digits=(16, 2), readonly=True)

    # REFERENCES summary
    document_name = fields.Char(string='Document', readonly=True)
    sent_under = fields.Char(string='Sent Under', readonly=True)
    new_receipt_reference = fields.Char(string='New Receipt Reference', readonly=True)

    # Replacement options
    replacement_mode = fields.Selection([
        ('same_document', 'Issue a new receipt for the same document (-R reference)'),
        ('other_document', 'The correct receipt is already issued on another document'),
    ], string='Correct Receipt', default='same_document', required=True)
    replacement_receipt_id = fields.Many2one(
        'tra.lite.receipt', string='Existing Correct Receipt',
        domain="[('id', '!=', receipt_id), ('status', 'in', ('success', 'replaced'))]")
    reason = fields.Char(string='Reason')
    explanation = fields.Text(string='Explanation')

    @api.model
    def _next_replacement_reference(self, receipt):
        """Build the next replacement reference such as INV-2026-01755-R-R1."""
        base_ref = (receipt.trader_invoice_no or (receipt.move_id.name if receipt.move_id else '') or '').strip()
        if not base_ref:
            return ''
        match = re.search(r'-R(\d+)$', base_ref, flags=re.IGNORECASE)
        if match:
            prefix = base_ref[:match.start()]
            next_num = int(match.group(1)) + 1
            return f'{prefix}-R{next_num}'
        return f'{base_ref}-R1'

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        active_id = self.env.context.get('active_id')
        if active_id:
            receipt = self.env['tra.lite.receipt'].browse(active_id).exists()
            if receipt:
                rct_label = receipt.receipt_number or receipt.trader_invoice_no or str(receipt.id)
                res.update({
                    'receipt_id': receipt.id,
                    'dialog_title': _('Replace TRA Receipt #%s', rct_label),
                    'receipt_number': receipt.receipt_number or '',
                    'receipt_date': receipt.receipt_date,
                    'customer_name': receipt.customer_name or (receipt.move_id.partner_id.name if receipt.move_id and receipt.move_id.partner_id else ''),
                    'total_incl_tax': receipt.total_amount,
                    'document_name': receipt.move_id.name if receipt.move_id else (receipt.trader_invoice_no or ''),
                    'sent_under': receipt.trader_invoice_no or '',
                    'new_receipt_reference': self._next_replacement_reference(receipt),
                })
        return res

    def action_mark_as_replaced(self):
        """Mark the current receipt as replaced and store replacement justification metadata."""
        self.ensure_one()
        check_tralite_access(self.env, 'manage')
        receipt = self.receipt_id.sudo()
        if not receipt:
            raise UserError(_('No receipt found to replace.'))

        clean_reason = (self.reason or '').strip()
        clean_explanation = (self.explanation or '').strip()

        vals = {
            'is_latest': False,
            'status': 'replaced',
            'replacement_mode': self.replacement_mode,
            'replacement_reason': clean_reason or False,
            'replacement_explanation': clean_explanation or False,
            'replaced_by_user_id': self.env.user.id,
            'replaced_at': fields.Datetime.now(),
        }
        if self.replacement_mode == 'other_document' and self.replacement_receipt_id:
            vals['replacement_receipt_id'] = self.replacement_receipt_id.id
            self.replacement_receipt_id.sudo().write({'replaced_receipt_id': receipt.id})

        receipt.write(vals)

        note_parts = [_('Marked as replaced by %s.', self.env.user.name)]
        if self.replacement_mode == 'other_document':
            note_parts.append(_('Mode: Correct receipt already issued on another document.'))
            if self.replacement_receipt_id:
                note_parts.append(_(
                    'Correct receipt: %s.',
                    self.replacement_receipt_id.receipt_number or self.replacement_receipt_id.trader_invoice_no,
                ))
        else:
            note_parts.append(_('Mode: Issue a new receipt for the same document (-R reference).'))
        if self.new_receipt_reference:
            note_parts.append(_('New reference: %s.', self.new_receipt_reference))
        if clean_reason:
            note_parts.append(_('Reason: %s.', clean_reason))
        if clean_explanation:
            note_parts.append(_('Explanation: %s.', clean_explanation))
        note = ' '.join(note_parts)

        if receipt.move_id:
            receipt.move_id.message_post(body=note)

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'tra.lite.receipt',
            'res_id': receipt.id,
            'view_mode': 'form',
            'target': 'current',
        }