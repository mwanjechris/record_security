from odoo import api, fields, models


class RecordSecurityLog(models.Model):
    _name = 'record.security.log'
    _description = 'Record Security Access Log'
    _order = 'access_date desc'

    model_id = fields.Many2one('ir.model', string='Model', required=True, ondelete='cascade')
    model_name = fields.Char(
        related='model_id.model', store=True, readonly=True, string='Technical Model',
    )
    res_id = fields.Integer(string='Record ID', required=True)
    res_name = fields.Char(string='Record Name')
    user_id = fields.Many2one(
        'res.users', string='User', required=True,
        default=lambda self: self.env.user,
    )
    access_date = fields.Datetime(
        string='Date/Time', required=True, default=fields.Datetime.now,
    )
    access_type = fields.Selection(
        selection=[
            ('view', 'Viewed'),
            ('unlock', 'Unlocked'),
            ('failed', 'Failed PIN Attempt'),
            ('write_blocked', 'Write Blocked'),
            ('edit', 'Edited (after unlock)'),
            ('lock', 'Locked'),
            ('reset', 'PIN Reset'),
            ('manager_override', 'Manager Override'),
        ],
        string='Event',
        required=True,
    )
    success = fields.Boolean(string='Succeeded', default=True)
    notes = fields.Text()

    # Logs are append-only
    def write(self, vals):
        # Allow only trivial corrections by admin; normal users cannot edit logs
        if not self.env.su:
            raise NotImplementedError('Access logs are immutable.')
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            raise NotImplementedError('Access logs cannot be deleted.')
        return super().unlink()
