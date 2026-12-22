{
    'name': 'TechLink Backend',
    'version': '18.0.1.0.0',
    'summary': 'REST API and back office for TechLink Tanzania',
    'category': 'Services',
    'author': 'TechLink Tanzania',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'portal', 'mail'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'views/views.xml',
    ],
    'application': True,
    'installable': True,
}
