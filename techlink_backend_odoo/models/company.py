from odoo import fields, models


class Client(models.Model):
    _name = 'techlink.client'
    _description = 'Software Company Client'
    _order = 'id desc'
    _rec_name = 'company_name'

    provider_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    company_name = fields.Char(required=True)
    contact_person = fields.Char()
    email = fields.Char()
    phone = fields.Char()
    service = fields.Char()
    status = fields.Char(default='Active')
    location = fields.Char()
    industry = fields.Char()
    description = fields.Text()
    notes = fields.Text()
    project_progress = fields.Integer()
    project_status = fields.Char()
    project_start_date = fields.Date()
    project_end_date = fields.Date()


class Staff(models.Model):
    _name = 'techlink.staff'
    _description = 'Software Company Staff'
    _order = 'id desc'

    provider_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    name = fields.Char(required=True)
    email = fields.Char()
    phone = fields.Char()
    role = fields.Char()
    department = fields.Char()
    status = fields.Char(default='Active')
