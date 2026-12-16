from odoo import models, fields, _
from odoo.exceptions import UserError

from ..models.tra_lite_config import check_tralite_access


class TraLiteZReportPrintWizard(models.TransientModel):
    _name = 'tra.lite.zreport.print.wizard'
    _description = 'Print TRA Lite Z-Reports'

    date_from = fields.Date(string='Date From', required=True, default=fields.Date.context_today)
    date_to = fields.Date(string='Date To', required=True, default=fields.Date.context_today)

    def action_print(self):
        """Print the Z-Reports already synced for the chosen dates."""
        self.ensure_one()
        check_tralite_access(self.env, 'view')
        if self.date_to < self.date_from:
            raise UserError(_('The end date is before the start date.'))
        reports = self.env['tra.lite.zreport'].search(
            [('report_date', '>=', self.date_from), ('report_date', '<=', self.date_to),
             ('company_id', 'in', [self.env.company.id, False])],
            order='report_date asc, id asc')
        if not reports:
            raise UserError(_(
                'There is no Z-Report between %(date_from)s and %(date_to)s. '
                'Use TRA Lite > Reports > Sync Z-Reports first.',
                date_from=self.date_from, date_to=self.date_to))
        return self.env.ref('primesoft_lite_tra.action_report_tra_lite_zreport').report_action(reports)
