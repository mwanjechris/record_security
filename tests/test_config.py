from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import RecordSecurityCase


@tagged('record_security', 'config')
class TestRecordSecurityConfig(RecordSecurityCase):

    def test_config_created(self):
        """Config record for res.partner exists and is active."""
        self.assertTrue(self.config.active)
        self.assertEqual(self.config.model_name, 'res.partner')

    def test_duplicate_model_raises(self):
        """Cannot create two configs for the same model."""
        with self.assertRaises(Exception):
            self.env['record.security.config'].create({
                'name': 'Duplicate',
                'model_id': self.partner_model.id,
            })

    def test_pin_count_computed(self):
        """pin_count reflects active locks on the model."""
        before = self.config.pin_count
        self._lock_partner()
        self.config.invalidate_recordset()
        self.assertGreater(self.config.pin_count, before)

    def test_log_count_computed(self):
        """log_count grows when a log entry is created."""
        before = self.config.log_count
        self.env['record.security.log'].sudo().create({
            'model_id': self.partner_model.id,
            'res_id': self.partner.id,
            'res_name': 'X',
            'user_id': self.env.user.id,
            'access_type': 'view',
            'success': True,
        })
        self.config.invalidate_recordset()
        self.assertGreater(self.config.log_count, before)

    def test_action_view_locked_records(self):
        """action_view_locked_records returns an act_window for record.security.pin."""
        action = self.config.action_view_locked_records()
        self.assertEqual(action['res_model'], 'record.security.pin')
        self.assertIn(('model_name', '=', 'res.partner'), action['domain'])

    def test_action_view_logs(self):
        """action_view_logs returns an act_window for record.security.log."""
        action = self.config.action_view_logs()
        self.assertEqual(action['res_model'], 'record.security.log')
