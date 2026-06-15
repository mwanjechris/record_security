from datetime import timedelta

from odoo import api, fields, models


class RecordSecuritySession(models.Model):
    """Tracks per-user, per-record unlock sessions so the user only enters the PIN once."""

    _name = 'record.security.session'
    _description = 'Record Security Unlock Session'
    _order = 'unlock_date desc'

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade')
    model_name = fields.Char(required=True, string='Model')
    res_id = fields.Integer(required=True, string='Record ID')
    res_name = fields.Char(string='Record Name')
    unlock_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    expire_date = fields.Datetime(string='Expires At', readonly=True)
    is_valid = fields.Boolean(
        string='Valid', compute='_compute_is_valid', store=False, search='_search_is_valid',
    )

    _sql_constraints = [
        (
            'unique_user_record',
            'UNIQUE(user_id, model_name, res_id)',
            'An unlock session already exists for this user/record combination.',
        ),
    ]

    # ------------------------------------------------------------------ #
    #  Computed                                                             #
    # ------------------------------------------------------------------ #

    @api.depends('expire_date')
    def _compute_is_valid(self):
        now = fields.Datetime.now()
        for session in self:
            session.is_valid = not session.expire_date or session.expire_date > now

    def _search_is_valid(self, operator, value):
        now = fields.Datetime.now()
        if (operator == '=' and value) or (operator == '!=' and not value):
            return ['|', ('expire_date', '=', False), ('expire_date', '>', now)]
        return ['&', ('expire_date', '!=', False), ('expire_date', '<=', now)]

    # ------------------------------------------------------------------ #
    #  Public API                                                           #
    # ------------------------------------------------------------------ #

    @api.model
    def create_session(self, model_name: str, res_id: int, res_name: str, timeout_minutes: int = 60):
        """Create or refresh an unlock session for the current user."""
        now = fields.Datetime.now()
        expire = now + timedelta(minutes=timeout_minutes) if timeout_minutes else False

        existing = self.search([
            ('user_id', '=', self.env.user.id),
            ('model_name', '=', model_name),
            ('res_id', '=', res_id),
        ], limit=1)

        if existing:
            existing.write({'unlock_date': now, 'expire_date': expire})
            return existing

        return self.create({
            'user_id': self.env.user.id,
            'model_name': model_name,
            'res_id': res_id,
            'res_name': res_name,
            'unlock_date': now,
            'expire_date': expire,
        })

    @api.model
    def invalidate_session(self, model_name: str, res_id: int):
        """Explicitly expire the current user's session for a record."""
        self.search([
            ('user_id', '=', self.env.user.id),
            ('model_name', '=', model_name),
            ('res_id', '=', res_id),
        ]).unlink()

    @api.model
    def gc_expired(self):
        """Scheduled-action helper to clean up expired sessions."""
        expired = self.search([
            ('expire_date', '!=', False),
            ('expire_date', '<=', fields.Datetime.now()),
        ])
        expired.unlink()
