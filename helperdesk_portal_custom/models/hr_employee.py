import secrets

from odoo import _, models, fields
from odoo.exceptions import UserError

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I to avoid confusion


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # Visible/readable only to HR officers (and the portal service account,
    # which must be in the same group).
    portal_login = fields.Char(string="Portal Login", copy=False, index=True, groups="hr.group_hr_user")
    portal_password_hash = fields.Char(string="Portal Password Hash", copy=False, groups="hr.group_hr_user")
    portal_verification_code = fields.Char(string="Registration Code", copy=False, groups="hr.group_hr_user")
    portal_active = fields.Boolean(string="Portal Access Enabled", copy=False, groups="hr.group_hr_user")

    _sql_constraints = [
        ("portal_login_unique", "unique(portal_login)", "This portal login is already used by another employee."),
    ]

    def action_generate_portal_code(self):
        for emp in self:
            if emp.portal_login:
                raise UserError(_("%s is already registered. Reset portal access first.", emp.name))
            emp.portal_verification_code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        return True

    def action_reset_portal_access(self):
        self.write({
            "portal_login": False,
            "portal_password_hash": False,
            "portal_verification_code": False,
            "portal_active": False,
        })
        return True
