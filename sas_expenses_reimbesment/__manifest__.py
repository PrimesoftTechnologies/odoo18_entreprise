{
    'name': 'SAS Expenses Reimbursement Report',
    'version': '18.0.1.0.0',
    'category': 'Human Resources/Expenses',
    'summary': 'Print expenses report filtered by date range, employee, and reimbursement status',
    'description': """
Adds a "Print" / "Print Reimbursement" button on the Expense list and form, an entry in the
Action menu (list & form) and in Expenses > Reporting. The button opens a wizard
with Start Date, End Date, Employee, and Reimbursement status and prints a PDF report.
    """,
    'author': 'SAS',
    'license': 'LGPL-3',
    # NOTE: add the technical name of your custom clearance module here
    # (the one that defines `is_reimbursed` etc. on hr.expense), e.g.
    # 'depends': ['hr_expense', 'web', 'your_clearance_module'],
    'depends': ['hr_expense', 'web'],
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
            'sas_expenses_reimbesment/static/src/js/expense_create_report_patch.js',
        ],
    },
    'installable': True,
    'application': False,
}