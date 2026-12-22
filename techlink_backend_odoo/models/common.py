from odoo import api, fields, models, _
from odoo.exceptions import AccessError


def check_admin(env):
    """Back-office actions are for TechLink admins only (also over RPC)."""
    if not (env.su or env.user.has_group('techlink_backend_odoo.group_admin')):
        raise AccessError(_('Only TechLink administrators can do this.'))


class Notification(models.Model):
    _name = 'techlink.notification'
    _description = 'TechLink Notification'
    _order = 'id desc'
    _rec_name = 'title'

    user_id = fields.Many2one('res.users', 'Recipient', required=True, ondelete='cascade', index=True)
    title = fields.Char(required=True)
    message = fields.Text()
    type = fields.Char(default='system')
    is_read = fields.Boolean()

    @api.model
    def push(self, users, title, message, type='system'):
        return self.sudo().create([
            {'user_id': u.id, 'title': title, 'message': message, 'type': type} for u in users])

    @api.model
    def push_admins(self, title, message, type='system'):
        admins = self.env.ref('techlink_backend_odoo.group_admin').sudo().users
        return self.push(admins, title, message, type)


class Activity(models.Model):
    _name = 'techlink.activity'
    _description = 'TechLink Activity'
    _order = 'id desc'
    _rec_name = 'description'

    user_id = fields.Many2one('res.users', ondelete='set null', index=True)
    action = fields.Char(required=True, index=True)
    description = fields.Char()
    target_type = fields.Char()
    target_name = fields.Char()
    ip_address = fields.Char()

    @api.model
    def log(self, user, action, description, target_type=False, target_name=False, ip=False):
        return self.sudo().create({
            'user_id': user.id if user else False, 'action': action, 'description': description,
            'target_type': target_type, 'target_name': target_name, 'ip_address': ip})


class Token(models.Model):
    _name = 'techlink.token'
    _description = 'TechLink Login Session'

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    expires = fields.Datetime(required=True)

    @api.autovacuum
    def _gc_tokens(self):
        self.search([('expires', '<', fields.Datetime.now())]).unlink()


class ResetCode(models.Model):
    _name = 'techlink.reset.code'
    _description = 'TechLink Password Reset'

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    code_hash = fields.Char()
    token_hash = fields.Char(index=True)
    expires = fields.Datetime(required=True)
    attempts = fields.Integer()

    @api.autovacuum
    def _gc_codes(self):
        self.search([('create_date', '<', fields.Datetime.subtract(fields.Datetime.now(), days=1))]).unlink()


class SecurityQuestion(models.Model):
    _name = 'techlink.security.question'
    _description = 'TechLink Security Question'

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    question = fields.Char(required=True)
    answer_hash = fields.Char(required=True)


class Settings(models.Model):
    _name = 'techlink.settings'
    _description = 'TechLink Settings'
    _rec_name = 'platform_name'

    platform_name = fields.Char(default='TechLink Tanzania')
    platform_email = fields.Char(default='info@techlink.co.tz')
    platform_phone = fields.Char(default='+255 795 539 579')
    platform_address = fields.Char(default='Dar es Salaam, Tanzania')
    currency = fields.Char(default='TZS')
    timezone = fields.Char(default='Africa/Dar_es_Salaam')
    maintenance_mode = fields.Boolean()
    registration_open = fields.Boolean(default=True)
    auto_approve_projects = fields.Boolean()

    mpesa_number = fields.Char(default='+255 795 539 579')
    airtel_number = fields.Char(default='+255 777 111 111')
    halopesa_number = fields.Char(default='+255 777 000 000')
    mixx_number = fields.Char(default='+255 762 292 250')
    crdb_account = fields.Char(default='015 295 398 2600')
    nmb_account = fields.Char(default='200 000 000')
    bank_name = fields.Char(default='CRDB Bank')
    account_name = fields.Char(default='TechLink Tanzania')

    email_notifications = fields.Boolean(default=True)
    sms_notifications = fields.Boolean()
    new_user_alert = fields.Boolean(default=True)
    new_project_alert = fields.Boolean(default=True)
    payment_alert = fields.Boolean(default=True)
    subscription_alert = fields.Boolean(default=True)
    daily_digest = fields.Boolean()

    two_factor_auth = fields.Boolean()
    session_timeout = fields.Integer('Session (minutes)', default=1440)
    max_login_attempts = fields.Integer(default=5)
    password_policy = fields.Selection(
        [('low', 'Low'), ('medium', 'Medium'), ('high', 'High')], default='medium')

    @api.model
    def get(self):
        return self.sudo().search([], limit=1) or self.sudo().create({})
