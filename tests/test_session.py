from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'session')
class TestRecordSecuritySession(RecordSecurityCase):

    def test_create_session(self):
        session = self._create_session(self.user_regular)
        self.assertTrue(session.exists())
        self.assertEqual(session.user_id, self.user_regular)
        self.assertEqual(session.model_name, 'res.partner')
        self.assertEqual(session.res_id, self.partner.id)
        self.assertTrue(session.is_valid)

    def test_session_refreshed_not_duplicated(self):
        """Creating a second session for the same user/record refreshes the existing one."""
        s1 = self._create_session(self.user_regular)
        s2 = self._create_session(self.user_regular)
        self.assertEqual(s1.id, s2.id)

    def test_session_expires(self):
        """A session with an expire_date in the past is invalid."""
        session = self._create_session(self.user_regular)
        past = fields.Datetime.now() - timedelta(hours=2)
        session.sudo().write({'expire_date': past})
        session.invalidate_recordset()
        self.assertFalse(session.is_valid)

    def test_invalidate_session(self):
        """invalidate_session removes the session for a user/record."""
        self._create_session(self.user_regular)
        self.env['record.security.session'].sudo().with_user(self.user_regular).invalidate_session(
            'res.partner', self.partner.id,
        )
        remaining = self.env['record.security.session'].sudo().search([
            ('user_id', '=', self.user_regular.id),
            ('model_name', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
        ])
        self.assertFalse(remaining)

    def test_gc_expired(self):
        """gc_expired removes sessions whose expire_date is in the past."""
        session = self._create_session(self.user_regular)
        past = fields.Datetime.now() - timedelta(hours=1)
        session.sudo().write({'expire_date': past})
        self.env['record.security.session'].sudo().gc_expired()
        self.assertFalse(session.exists())
