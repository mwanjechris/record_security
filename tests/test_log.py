from odoo.exceptions import NotImplementedError
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'log')
class TestRecordSecurityLog(RecordSecurityCase):

    def _make_log(self, access_type='view', success=True):
        return self.env['record.security.log'].sudo().create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
            'res_name': self.partner.display_name,
            'user_id': self.env.user.id,
            'access_type': access_type,
            'success': success,
        })

    def test_log_created(self):
        log = self._make_log('unlock', True)
        self.assertTrue(log.exists())
        self.assertEqual(log.access_type, 'unlock')
        self.assertTrue(log.success)

    def test_log_immutable_write(self):
        """Non-superuser cannot update logs."""
        log = self._make_log()
        with self.assertRaises(NotImplementedError):
            log.with_user(self.user_manager).write({'notes': 'tamper'})

    def test_log_immutable_unlink(self):
        """Non-superuser cannot delete logs."""
        log = self._make_log()
        with self.assertRaises(NotImplementedError):
            log.with_user(self.user_admin).unlink()

    def test_blocked_write_creates_log(self):
        """A blocked write attempt creates a write_blocked log entry."""
        self._lock_partner('2222')
        before = self.env['record.security.log'].sudo().search_count([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('access_type', '=', 'write_blocked'),
        ])
        try:
            self.partner.with_user(self.user_regular).write({'name': 'nope'})
        except Exception:
            pass
        after = self.env['record.security.log'].sudo().search_count([
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('access_type', '=', 'write_blocked'),
        ])
        self.assertGreater(after, before)

    def test_multiple_access_types_selectable(self):
        """All defined selection values are accepted."""
        for atype in ('view', 'unlock', 'failed', 'write_blocked', 'edit', 'lock', 'reset', 'manager_override'):
            log = self._make_log(atype)
            self.assertEqual(log.access_type, atype)
