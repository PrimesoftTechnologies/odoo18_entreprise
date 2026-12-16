from odoo import models, fields


class TraLitePeriodicWizard(models.TransientModel):
    _name = 'tra.lite.periodic.wizard'
    _description = 'Fetch TRA Lite Periodic Report'

    date_from = fields.Date(string='From', required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(string='To', required=True, default=fields.Date.context_today)

    def action_fetch(self):
        self.ensure_one()
        report = self.env['tra.lite.periodic.report'].fetch_report(self.date_from, self.date_to)
        return {'type': 'ir.actions.act_window', 'res_model': 'tra.lite.periodic.report',
                'res_id': report.id, 'view_mode': 'form', 'target': 'current'}
