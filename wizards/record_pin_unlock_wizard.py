from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class RecordPinUnlockWizard(models.TransientModel):
    """Wizard for entering a PIN to unlock a record for the current session."""

    _name = 'record.pin.unlock.wizard'
    _description = 'Unlock Record — Enter PIN'

    model_name = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    res_name = fields.Char(string='Record')
    pin = fields.Char(string='PIN', required=True)
    is_locked = fields.Boolean(compute='_compute_is_locked')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        res['model_name'] = ctx.get('default_model_name', '')
        res['res_id'] = ctx.get('default_res_id', 0)
        res['res_name'] = ctx.get('default_res_name', '')
        return res

    @api.depends('model_name', 'res_id')
    def _compute_is_locked(self):
        for wiz in self:
            pin = self.env['record.security.pin'].sudo().search([
                ('model_name', '=', wiz.model_name),
                ('res_id', '=', wiz.res_id),
                ('is_locked', '=', True),
            ], limit=1)
            wiz.is_locked = bool(pin)

    def action_unlock(self):
        self.ensure_one()
        Pin = self.env['record.security.pin'].sudo()
        IrModel = self.env['ir.model'].sudo()

        ir_model = IrModel.search([('model', '=', self.model_name)], limit=1)
        if not ir_model:
            raise UserError(_('Model "%s" not found.') % self.model_name)

        pin = Pin.search([
            ('model_id', '=', ir_model.id),
            ('res_id', '=', self.res_id),
            ('is_locked', '=', True),
        ], limit=1)

        if not pin:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'type': 'info',
                    'message': _('This record is not currently locked.'),
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        if not pin.verify_pin(self.pin):
            self.env['record.security.log'].sudo().create({
                'model_id': ir_model.id,
                'res_id': self.res_id,
                'res_name': self.res_name,
                'user_id': self.env.user.id,
                'access_type': 'failed',
                'success': False,
                'notes': 'Incorrect PIN entered.',
            })
            raise ValidationError(_('Incorrect PIN. Access denied.'))

        # Valid — create a session
        cfg = self.env['record.security.config'].sudo().search([
            ('model_name', '=', self.model_name),
            ('active', '=', True),
        ], limit=1)
        timeout = cfg.session_timeout_minutes if cfg else 60

        self.env['record.security.session'].sudo().create_session(
            self.model_name, self.res_id, self.res_name, timeout,
        )

        pin.write({
            'unlocked_by': self.env.user.id,
            'unlocked_date': fields.Datetime.now(),
        })

        self.env['record.security.log'].sudo().create({
            'model_id': ir_model.id,
            'res_id': self.res_id,
            'res_name': self.res_name,
            'user_id': self.env.user.id,
            'access_type': 'unlock',
            'success': True,
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _(
                    'Record "%s" unlocked for this session (%s minutes).'
                ) % (self.res_name, timeout or '∞'),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
