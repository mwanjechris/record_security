from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'wizard')
class TestWizards(RecordSecurityCase):

    # ------------------------------------------------------------------ #
    #  Lock wizard                                                          #
    # ------------------------------------------------------------------ #

    def test_lock_wizard_creates_pin(self):
        wiz = self.env['record.lock.wizard'].sudo().create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'new_pin': '4321',
            'confirm_pin': '4321',
        })
        result = wiz.action_lock()
        self.assertEqual(result['params']['type'], 'success')
        pin = self.env['record.security.pin'].sudo().search([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('is_locked', '=', True),
        ], limit=1)
        self.assertTrue(pin)

    def test_lock_wizard_pin_mismatch(self):
        wiz = self.env['record.lock.wizard'].sudo().create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'new_pin': '4321',
            'confirm_pin': '9999',
        })
        with self.assertRaises(ValidationError):
            wiz.action_lock()

    def test_lock_wizard_pin_too_short(self):
        wiz = self.env['record.lock.wizard'].sudo().create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'new_pin': '12',
            'confirm_pin': '12',
        })
        with self.assertRaises(ValidationError):
            wiz.action_lock()

    # ------------------------------------------------------------------ #
    #  Unlock wizard                                                        #
    # ------------------------------------------------------------------ #

    def test_unlock_wizard_correct_pin(self):
        self._lock_partner('7777')
        wiz = self.env['record.pin.unlock.wizard'].with_user(self.user_regular).create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'pin': '7777',
        })
        result = wiz.action_unlock()
        self.assertEqual(result['params']['type'], 'success')
        session = self.env['record.security.session'].sudo().search([
            ('user_id', '=', self.user_regular.id),
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('is_valid', '=', True),
        ], limit=1)
        self.assertTrue(session)

    def test_unlock_wizard_wrong_pin_logs_failure(self):
        self._lock_partner('7777')
        wiz = self.env['record.pin.unlock.wizard'].with_user(self.user_regular).create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'pin': '0000',
        })
        with self.assertRaises(ValidationError):
            wiz.action_unlock()
        failed_log = self.env['record.security.log'].sudo().search([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('access_type', '=', 'failed'),
            ('success', '=', False),
        ], limit=1)
        self.assertTrue(failed_log)

    # ------------------------------------------------------------------ #
    #  Reset wizard                                                         #
    # ------------------------------------------------------------------ #

    def test_reset_wizard_by_manager(self):
        self._lock_partner('1111')
        wiz = self.env['record.pin.reset.wizard'].with_user(self.user_manager).create({
            'model_name': 'res.partner',
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'new_pin': '8888',
            'confirm_pin': '8888',
            'reason': 'User forgot PIN.',
        })
        result = wiz.action_reset()
        self.assertEqual(result['params']['type'], 'success')
        pin = self.env['record.security.pin'].sudo().search([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
        ], limit=1)
        self.assertTrue(pin.verify_pin('8888'))

    def test_reset_wizard_blocked_for_regular_user(self):
        self._lock_partner('1111')
        with self.assertRaises(UserError):
            wiz = self.env['record.pin.reset.wizard'].with_user(self.user_regular).create({
                'model_name': 'res.partner',
                'res_id': self.partner.id,
                'res_name': self.partner.display_name,
                'new_pin': '2222',
                'confirm_pin': '2222',
                'reason': 'Trying to hack.',
            })
            wiz.action_reset()
