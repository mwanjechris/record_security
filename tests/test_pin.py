from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'pin')
class TestRecordSecurityPin(RecordSecurityCase):

    # ------------------------------------------------------------------ #
    #  PIN hashing                                                          #
    # ------------------------------------------------------------------ #

    def test_set_and_verify_pin(self):
        pin_rec = self._lock_partner('5678')
        self.assertTrue(pin_rec.verify_pin('5678'))
        self.assertFalse(pin_rec.verify_pin('0000'))
        self.assertFalse(pin_rec.verify_pin(''))

    def test_pin_hash_not_plain_text(self):
        pin_rec = self._lock_partner('mysecret')
        self.assertNotIn('mysecret', pin_rec.pin_hash or '')

    def test_pin_too_short_raises(self):
        pin_rec = self.env['record.security.pin'].sudo().create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
        })
        with self.assertRaises(ValidationError):
            pin_rec.set_pin('123')

    def test_empty_pin_raises(self):
        pin_rec = self.env['record.security.pin'].sudo().create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
        })
        with self.assertRaises(ValidationError):
            pin_rec.set_pin('')

    # ------------------------------------------------------------------ #
    #  Write locking (require_pin_to_write)                                 #
    # ------------------------------------------------------------------ #

    def test_write_blocked_for_locked_record(self):
        """Regular user cannot write to a locked record without a session."""
        self._lock_partner('9999')
        with self.assertRaises(UserError):
            self.partner.with_user(self.user_regular).write({'name': 'Should Fail'})

    def test_write_allowed_after_session(self):
        """Write succeeds once the user has a valid unlock session."""
        self._lock_partner('9999')
        self._create_session(self.user_regular)
        self.partner.with_user(self.user_regular).write({'name': 'Should Succeed'})
        self.assertEqual(self.partner.name, 'Should Succeed')

    def test_pin_manager_bypasses_write_lock(self):
        """PIN Manager can write to locked records without a session."""
        self._lock_partner('1111')
        self.partner.with_user(self.user_manager).write({'name': 'Manager Override'})
        self.assertEqual(self.partner.name, 'Manager Override')

    # ------------------------------------------------------------------ #
    #  Read locking (require_pin_to_read)                                   #
    # ------------------------------------------------------------------ #

    def _enable_read_lock(self):
        """Helper: turn on require_pin_to_read for the partner config."""
        self.config.sudo().write({'require_pin_to_read': True})

    def test_read_allowed_without_read_lock(self):
        """When require_pin_to_read is False, read is always permitted (just logged)."""
        self.assertFalse(self.config.require_pin_to_read)
        self._lock_partner('1234')
        # Should NOT raise — reading is logged but not blocked
        result = self.partner.with_user(self.user_regular).read(['name'])
        self.assertTrue(result)

    def test_read_blocked_when_require_pin_to_read_enabled(self):
        """With require_pin_to_read=True, locked record cannot be read without a session."""
        self._enable_read_lock()
        self._lock_partner('1234')
        with self.assertRaises(UserError):
            self.partner.with_user(self.user_regular).read(['name'])

    def test_read_allowed_after_session(self):
        """With a valid session, read is permitted even with require_pin_to_read=True."""
        self._enable_read_lock()
        self._lock_partner('1234')
        self._create_session(self.user_regular)
        result = self.partner.with_user(self.user_regular).read(['name'])
        self.assertTrue(result)

    def test_pin_manager_bypasses_read_lock(self):
        """PIN Manager can always read locked records."""
        self._enable_read_lock()
        self._lock_partner('1234')
        result = self.partner.with_user(self.user_manager).read(['name'])
        self.assertTrue(result)

    def test_read_block_creates_failed_log(self):
        """A blocked read attempt logs a 'failed' event."""
        self._enable_read_lock()
        self._lock_partner('1234')
        before = self.env['record.security.log'].sudo().search_count([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('access_type', '=', 'failed'),
        ])
        try:
            self.partner.with_user(self.user_regular).read(['name'])
        except UserError:
            pass
        after = self.env['record.security.log'].sudo().search_count([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('access_type', '=', 'failed'),
        ])
        self.assertGreater(after, before)

    def test_read_of_unlocked_record_not_blocked(self):
        """Non-locked records are always readable even when require_pin_to_read is on."""
        self._enable_read_lock()
        # No pin lock on self.partner
        result = self.partner.with_user(self.user_regular).read(['name'])
        self.assertTrue(result)

    # ------------------------------------------------------------------ #
    #  Misc constraints                                                     #
    # ------------------------------------------------------------------ #

    def test_duplicate_pin_record_raises(self):
        self._lock_partner()
        with self.assertRaises(Exception):
            self.env['record.security.pin'].sudo().create({
                'model_id': self.partner_model.id,
                'res_id': self.partner.id,
            })

    def test_direct_write_pin_hash_blocked_for_regular_user(self):
        pin_rec = self._lock_partner()
        with self.assertRaises(UserError):
            pin_rec.with_user(self.user_regular).write({'pin_hash': 'tamper'})
