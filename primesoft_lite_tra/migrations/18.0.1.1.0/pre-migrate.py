def migrate(cr, version):
    """Configurations are now per company. Give old ones without a company to the first company."""
    cr.execute("""
        UPDATE tra_lite_config
           SET company_id = (SELECT id FROM res_company ORDER BY id LIMIT 1)
         WHERE company_id IS NULL
    """)
