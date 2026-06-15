import hashlib
import os

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class RecordSecurityPin(models.Model):
    _name = 'record.security.pin'
    _description = 'Record PIN Lock'
    _order = 'locked_date desc'

    model_id = fields.Many2one(
        'ir.model', string='Model', required=True, ondelete='cascade',
    )
    model_name = fields.Char(
        related='model_id.model', store=True, readonly=True, string='Technical Model',
    )
    res_id = fields.Integer(string='Record ID', required=True)
    res_name = fields.Char(
        string='Record Name', compute='_compute_res_name', store=True,
    )
    is_locked = fields.Boolean(string='Locked', default=True)
    pin_hash = fields.Char(string='PIN Hash', readonly=True, copy=False)
    locked_by = fields.Many2one('res.users', string='Locked By', readonly=True)
    locked_date = fields.Datetime(string='Locked On', readonly=True)
    unlocked_by = fields.Many2one('res.users', string='Last Unlocked By', readonly=True)
    unlocked_date = fields.Datetime(string='Last Unlocked On', readonly=True)
    notes = fields.Text()

    _sql_constraints = [
        ('unique_record', 'UNIQUE(model_id, res_id)', 'A PIN lock already exists for this record.'),
    ]

    # ------------------------------------------------------------------ #
    #  Computed                                                             #
    # ------------------------------------------------------------------ #

    @api.depends('model_name', 'res_id')
    def _compute_res_name(self):
        for pin in self:
            if pin.model_name and pin.res_id and pin.model_name in self.env:
                try:
                    record = self.env[pin.model_name].sudo().browse(pin.res_id)
                    pin.res_name = record.display_name if record.exists() else _('(deleted)')
                except Exception:
                    pin.res_name = _('(unknown)')
            else:
                pin.res_name = False

    # ------------------------------------------------------------------ #
    #  PIN helpers                                                          #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _hash_pin(pin: str, salt: str | None = None) -> str:
        if not salt:
            salt = os.urandom(16).hex()
        digest = hashlib.sha256(f"{salt}{pin}".encode()).hexdigest()
        return f"{salt}:{digest}"

    @staticmethod
    def _verify_pin(pin: str, stored_hash: str) -> bool:
        if not stored_hash:
            return False
        parts = stored_hash.split(':', 1)
        if len(parts) != 2:
            return False
        salt, expected = parts
        actual = hashlib.sha256(f"{salt}{pin}".encode()).hexdigest()
        return actual == expected

    # ------------------------------------------------------------------ #
    #  Public API                                                           #
    # ------------------------------------------------------------------ #

    def set_pin(self, pin: str):
        """Hash and store a new PIN on this lock record."""
        self.ensure_one()
        if not pin or not pin.strip():
            raise ValidationError(_('PIN cannot be empty.'))
        if len(pin) < 4:
            raise ValidationError(_('PIN must be at least 4 characters.'))
        self.write({
            'pin_hash': self._hash_pin(pin),
            'locked_by': self.env.user.id,
            'locked_date': fields.Datetime.now(),
            'is_locked': True,
        })

    def verify_pin(self, pin: str) -> bool:
        """Return True if pin matches the stored hash."""
        self.ensure_one()
        return self._verify_pin(pin, self.pin_hash)

    def action_unlock(self):
        self.ensure_one()
        self.write({
            'is_locked': False,
            'unlocked_by': self.env.user.id,
            'unlocked_date': fields.Datetime.now(),
        })

    def action_re_lock(self):
        self.ensure_one()
        self.write({'is_locked': True})

    # ------------------------------------------------------------------ #
    #  ORM guard: only PIN managers can directly write pin_hash / is_locked #
    # ------------------------------------------------------------------ #

    def write(self, vals):
        protected = {'pin_hash', 'is_locked'}
        if protected & set(vals):
            if not (self.env.su or self.env.user.has_group('record_security.group_pin_manager')):
                raise UserError(_('Only PIN Managers can change the lock state directly.'))
        return super().write(vals)
