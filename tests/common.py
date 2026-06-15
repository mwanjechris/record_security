from odoo.tests.common import TransactionCase


class RecordSecurityCase(TransactionCase):
    """Base class: create users and a config for res.partner (always available)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Groups
        cls.grp_user = cls.env.ref('record_security.group_user')
        cls.grp_manager = cls.env.ref('record_security.group_pin_manager')
        cls.grp_admin = cls.env.ref('record_security.group_admin')

        # Users
        cls.user_regular = cls.env['res.users'].create({
            'name': 'Test Regular User',
            'login': 'test_rec_sec_user',
            'groups_id': [(6, 0, [cls.grp_user.id])],
        })
        cls.user_manager = cls.env['res.users'].create({
            'name': 'Test PIN Manager',
            'login': 'test_rec_sec_manager',
            'groups_id': [(6, 0, [cls.grp_manager.id])],
        })
        cls.user_admin = cls.env['res.users'].create({
            'name': 'Test Security Admin',
            'login': 'test_rec_sec_admin',
            'groups_id': [(6, 0, [cls.grp_admin.id])],
        })

        # Get ir.model for res.partner (always available)
        cls.partner_model = cls.env['ir.model'].search(
            [('model', '=', 'res.partner')], limit=1,
        )

        # Create an active security config for res.partner
        cls.config = cls.env['record.security.config'].create({
            'name': 'Test: Partners',
            'model_id': cls.partner_model.id,
            'require_pin_to_write': True,
            'require_pin_to_read': False,
            'session_timeout_minutes': 60,
        })

        # Apply the write patch
        cls.env['record.security.config']._apply_write_patch('res.partner')

        # A sample partner to lock
        cls.partner = cls.env['res.partner'].create({'name': 'Locked Test Partner'})

    def _lock_partner(self, pin='1234'):
        """Helper: lock cls.partner with a PIN and return the pin record."""
        Pin = self.env['record.security.pin'].sudo()
        ir_model = self.partner_model
        existing = Pin.search([('model_id', '=', ir_model.id), ('res_id', '=', self.partner.id)], limit=1)
        if existing:
            pin_rec = existing
        else:
            pin_rec = Pin.create({
                'model_id': ir_model.id,
                'res_id': self.partner.id,
                'res_name': self.partner.display_name,
            })
        pin_rec.set_pin(pin)
        return pin_rec

    def _create_session(self, user, pin='1234'):
        """Helper: create a valid unlock session for user on cls.partner."""
        return self.env['record.security.session'].sudo().with_user(user).create_session(
            'res.partner', self.partner.id, self.partner.display_name, 60,
        )
