{
    'name': 'Record Security',
    'version': '19.0.1.0.0',
    'category': 'Technical/Security',
    'summary': 'PIN-based record locking with access logging and manager controls',
    'description': """
Record Security
===============
Lock specific Odoo records with a PIN code. Features:

- Admins configure which models support PIN locking
- Pre-configured examples: Manufacturing Orders, BoMs, Products, Partners
- Hashed PIN storage (SHA-256 with salt)
- Session-based unlock (locked once, stays open for the session duration)
- Full access log: views, unlocks, failed attempts, blocked writes
- PIN Manager group: reset PINs and bypass locks
- Dynamic server actions injected into each configured model's Actions menu
    """,
    'author': 'Chris Mwanje',
    'depends': ['base', 'web'],
    'data': [
        'security/record_security_groups.xml',
        'security/ir.model.access.csv',
        'views/record_security_config_views.xml',
        'views/record_security_pin_views.xml',
        'views/record_security_log_views.xml',
        'views/record_security_session_views.xml',
        'wizard_views/record_lock_wizard_views.xml',
        'wizard_views/record_pin_unlock_wizard_views.xml',
        'wizard_views/record_pin_reset_wizard_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
