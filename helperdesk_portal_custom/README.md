# helperdesk_portal_custom (Odoo 18)

Adds:
- `helpdesk.ticket.portal_employee_id` ("Assigned Employee", Many2one to hr.employee)
- on `hr.employee`: portal_login, portal_password_hash, portal_verification_code, portal_active
- Employee form > "Helpdesk Portal" tab: generate registration code / reset portal access

## Install
1. Copy folder `helperdesk_portal_custom` into your Odoo addons path, restart Odoo.
2. Developer mode > Apps > Update Apps List > search "Helpdesk Portal Custom" > Install.
3. Create ONE service user (Settings > Users): Helpdesk = User (or Administrator), Employees = Officer.
   Then My Profile > Account Security > New API Key. Put it in the portal's `.env`.
