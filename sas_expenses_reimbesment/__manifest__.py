{
    'name': 'SAS Expenses Reimbursement Report',
    'version': '18.0.1.0.0',
    'category': 'Human Resources/Expenses',
    'summary': 'Print expenses report filtered by date range and reimbursement status',
    'description': """
Adds a "Print Reimbursement" button on the Expense list (next to New) and form, an entry in the
Action menu (list & form) and in Expenses > Reporting. The button opens a wizard
with Start Date, End Date and Reimbursement (Yes / No) and prints a PDF report.

 * Reimbursement = Yes -> expenses NOT yet reimbursed (not ticked)
 * Reimbursement = No  -> expenses ALREADY reimbursed (ticked)
    """,
    'author': 'SAS',
    'license': 'LGPL-3',
    # NOTE: add the technical name of your custom clearance module here
    # (the one that defines `is_reimbursed` etc. on hr.expense), e.g.
    # 'depends': ['hr_expense', 'your_clearance_module'],
    'depends': ['hr_expense'],
    'data': [
        'security/ir.model.access.csv',
        'report/report_paperformat.xml',
        'report/expense_reimbursement_report.xml',
        'report/expense_reimbursement_template.xml',
        'wizard/expense_reimbursement_wizard_views.xml',
        'views/hr_expense_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sas_expenses_reimbesment/static/src/xml/list_buttons.xml',
        ],
    },
    'installable': True,
    'application': False,
}
