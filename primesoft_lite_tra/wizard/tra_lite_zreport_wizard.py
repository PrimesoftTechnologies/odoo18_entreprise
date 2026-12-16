from odoo import models, fields, _


class TraLiteZReportWizard(models.TransientModel):
    _name = 'tra.lite.zreport.wizard'
    _description = 'Sync TRA Lite Z-Reports'

    date_from = fields.Date(string='From', required=True, default=fields.Date.context_today)
    date_to = fields.Date(string='To', required=True, default=fields.Date.context_today)

    def action_sync(self):
        self.ensure_one()
        new, updated = self.env['tra.lite.zreport'].sync_range(self.date_from, self.date_to)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Z-Reports Synced'),
                       'message': _('%(new)s new, %(updated)s updated.', new=new, updated=updated),
                       'type': 'success', 'sticky': False,
                       'next': {'type': 'ir.actions.act_window', 'res_model': 'tra.lite.zreport',
                                'view_mode': 'list,form', 'name': _('Z-Reports')}},
        }
