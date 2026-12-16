from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..models.tra_lite_config import check_tralite_access


class TraLiteReceiptConfirmWizard(models.TransientModel):
    _name = 'tra.lite.receipt.confirm.wizard'
    _description = 'Confirm TRA Lite Receipt Wizard'

    move_id = fields.Many2one('account.move', string='Invoice', required=True, readonly=True)
    dialog_title = fields.Char(readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)

    # CUSTOMER
    trader_invoice_no = fields.Char(string='TRA Reference', readonly=True)
    customer_name = fields.Char(string='Customer Name', readonly=True)
    customer_id_type = fields.Char(string='ID Type', readonly=True)
    customer_id = fields.Char(string='TIN / ID Number', readonly=True)
    customer_phone = fields.Char(string='Mobile', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer Record', readonly=True)

    # AMOUNTS SENT TO TRA
    line_count = fields.Integer(string='Lines', readonly=True)
    total_excl_tax = fields.Monetary(string='Total Excl. Tax', currency_field='currency_id', readonly=True)
    total_vat = fields.Monetary(string='VAT', currency_field='currency_id', readonly=True)
    total_incl_tax = fields.Monetary(string='Total Incl. Tax', currency_field='currency_id', readonly=True)
    invoice_total = fields.Monetary(string='Invoice Total', currency_field='currency_id', readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        move = self.env['account.move'].browse(
            self.env.context.get('active_id') if self.env.context.get('active_model') == 'account.move'
            else 0).exists()
        if not move:
            return res
        # Same checks and same data as the real send, so what is shown is what is sent
        move._tralite_check_allowed()
        items = move._tralite_lines()
        id_type, id_number, cust_name, phone = move._tralite_customer()
        total = round(sum(i['amount'] for i in items), 2)
        vat = round(sum(i['tax'] for i in items), 2)
        res.update({
            'move_id': move.id,
            'dialog_title': _('Confirm TRA Receipt for %s', move.name),
            'currency_id': move.currency_id.id,
            'trader_invoice_no': move._tralite_ref(),
            'customer_name': cust_name,
            'customer_id_type': {'1': 'TIN', '6': 'Telephone'}[id_type],
            'customer_id': id_number,
            'customer_phone': phone,
            'partner_id': move.partner_id.id,
            'line_count': len(items),
            'total_excl_tax': round(total - vat, 2),
            'total_vat': vat,
            'total_incl_tax': total,
            'invoice_total': move.amount_total,
        })
        return res

    def action_confirm_send(self):
        """Issue the receipt. The invoice is checked again: the data may have changed since the popup opened."""
        self.ensure_one()
        check_tralite_access(self.env, 'operate')
        move = self.move_id
        if not move:
            raise UserError(_('No invoice found for this receipt.'))
        move._tralite_check_allowed()
        # Close this popup and refresh the invoice behind it (after the animated receipt is shown)
        return move._tralite_notification(
            move._tralite_issue_receipt(), next_action={'type': 'ir.actions.act_window_close'})
