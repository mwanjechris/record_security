from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class RecordPinResetWizard(models.TransientModel):
    """PIN Managers use this to reset a record's PIN without knowing the old one."""

    _name = 'record.pin.reset.wizard'
    _description = 'Reset Record PIN (Manager)'

    model_name = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    res_name = fields.Char(string='Record')
    new_pin = fields.Char(string='New PIN', required=True)
    confirm_pin = fields.Char(string='Confirm New PIN', required=True)
    reason = fields.Text(string='Reason for Reset', required=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        res['model_name'] = ctx.get('default_model_name', '')
        res['res_id'] = ctx.get('default_res_id', 0)
        res['res_name'] = ctx.get('default_res_name', '')
        return res

    def action_reset(self):
        self.ensure_one()

        if not self.env.user.has_group('record_security.group_pin_manager'):
            raise UserError(_('Only PIN Managers can reset PINs.'))

        if self.new_pin != self.confirm_pin:
            raise ValidationError(_('PINs do not match.'))
        if len(self.new_pin) < 4:
            raise ValidationError(_('PIN must be at least 4 characters.'))

        Pin = self.env['record.security.pin'].sudo()
        IrModel = self.env['ir.model'].sudo()

        ir_model = IrModel.search([('model', '=', self.model_name)], limit=1)
        if not ir_model:
            raise UserError(_('Model "%s" not found.') % self.model_name)

        pin = Pin.search([
            ('model_id', '=', ir_model.id),
            ('res_id', '=', self.res_id),
        ], limit=1)

        if not pin:
            raise UserError(_('No PIN lock found for this record.'))

        pin.set_pin(self.new_pin)

        # Invalidate all existing sessions for this record
        self.env['record.security.session'].sudo().search([
            ('model_name', '=', self.model_name),
            ('res_id', '=', self.res_id),
        ]).unlink()

        self.env['record.security.log'].sudo().create({
            'model_id': ir_model.id,
            'res_id': self.res_id,
            'res_name': self.res_name,
            'user_id': self.env.user.id,
            'access_type': 'reset',
            'success': True,
            'notes': self.reason,
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('PIN for "%s" has been reset. All active sessions invalidated.') % self.res_name,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
