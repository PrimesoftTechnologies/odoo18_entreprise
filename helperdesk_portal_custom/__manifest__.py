{
    "name": "Helpdesk Portal Custom",
    "summary": "Assign helpdesk tickets to employees (no Odoo user needed) and store their portal login",
    "version": "18.0.1.0.0",
    "category": "Services/Helpdesk",
    "depends": ["helpdesk", "hr"],
    "data": [
        "views/helpdesk_ticket_views.xml",
        "views/hr_employee_views.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False,
}
