from odoo import fields, models


class HelpdeskTicket(models.Model):
    _inherit = "helpdesk.ticket"

    portal_employee_id = fields.Many2one(
        "hr.employee",
        string="Assigned Employee",
        tracking=True,
        index=True,
        copy=False,
        help="Employee who sees this ticket in the employee portal. "
             "The employee does not need an Odoo user.",
    )
