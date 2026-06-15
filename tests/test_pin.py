from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'pin')
class TestRecordSecurityPin(RecordSecurityCase):

    def test_set_and_verify_pin(self):
        """set_pin stores a hash; verify_pin validates correctly."""
        pin_rec = self._lock_partner('5678')
        self.assertTrue(pin_rec.verify_pin('5678'))
        self.assertFalse(pin_rec.verify_pin('0000'))
        self.assertFalse(pin_rec.verify_pin(''))

    def test_pin_hash_not_plain_text(self):
        """PIN is never stored in plain text."""
        pin_rec = self._lock_partner('mysecret')
        self.assertNotIn('mysecret', pin_rec.pin_hash or '')

    def test_pin_too_short_raises(self):
        """PINs shorter than 4 characters are rejected."""
        Pin = self.env['record.security.pin'].sudo()
        pin_rec = Pin.create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
        })
        with self.assertRaises(ValidationError):
            pin_rec.set_pin('123')

    def test_empty_pin_raises(self):
        Pin = self.env['record.security.pin'].sudo()
        pin_rec = Pin.create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
        })
        with self.assertRaises(ValidationError):
            pin_rec.set_pin('')

    def test_write_blocked_for_locked_record(self):
        """Regular user cannot write to a locked record without a session."""
        self._lock_partner('9999')
        with self.assertRaises(UserError):
            self.partner.with_user(self.user_regular).write({'name': 'Should Fail'})

    def test_write_allowed_after_session(self):
        """Write succeeds once the user has a valid unlock session."""
        self._lock_partner('9999')
        self._create_session(self.user_regular)
        # Should not raise
        self.partner.with_user(self.user_regular).write({'name': 'Should Succeed'})
        self.assertEqual(self.partner.name, 'Should Succeed')

    def test_pin_manager_bypasses_lock(self):
        """PIN Manager can write to locked records without a session."""
        self._lock_partner('1111')
        self.partner.with_user(self.user_manager).write({'name': 'Manager Override'})
        self.assertEqual(self.partner.name, 'Manager Override')

    def test_duplicate_pin_record_raises(self):
        """Cannot create two PIN entries for the same model+record."""
        self._lock_partner()
        with self.assertRaises(Exception):
            self.env['record.security.pin'].sudo().create({
                'model_id': self.partner_model.id,
                'res_id': self.partner.id,
            })

    def test_direct_write_pin_hash_blocked_for_regular_user(self):
        """Only PIN managers can directly change pin_hash."""
        pin_rec = self._lock_partner()
        with self.assertRaises(UserError):
            pin_rec.with_user(self.user_regular).write({'pin_hash': 'tamper'})
