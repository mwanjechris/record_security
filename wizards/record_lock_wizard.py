from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class RecordLockWizard(models.TransientModel):
    """Wizard that sets a PIN on a record, creating a record.security.pin entry."""

    _name = 'record.lock.wizard'
    _description = 'Lock Record with PIN'

    model_name = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    res_name = fields.Char(string='Record')
    new_pin = fields.Char(string='PIN', required=True)
    confirm_pin = fields.Char(string='Confirm PIN', required=True)
    notes = fields.Text(string='Notes (optional)')

    # ------------------------------------------------------------------ #
    #  Defaults                                                             #
    # ------------------------------------------------------------------ #

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        res['model_name'] = ctx.get('default_model_name', '')
        res['res_id'] = ctx.get('default_res_id', 0)
        res['res_name'] = ctx.get('default_res_name', '')
        return res

    # ------------------------------------------------------------------ #
    #  Actions                                                              #
    # ------------------------------------------------------------------ #

    def action_lock(self):
        self.ensure_one()
        if self.new_pin != self.confirm_pin:
            raise ValidationError(_('PINs do not match.'))
        if len(self.new_pin) < 4:
            raise ValidationError(_('PIN must be at least 4 characters.'))

        Pin = self.env['record.security.pin'].sudo()
        IrModel = self.env['ir.model'].sudo()

        ir_model = IrModel.search([('model', '=', self.model_name)], limit=1)
        if not ir_model:
            raise UserError(_('Model "%s" not found.') % self.model_name)

        existing = Pin.search([
            ('model_id', '=', ir_model.id),
            ('res_id', '=', self.res_id),
        ], limit=1)

        if existing:
            if existing.is_locked:
                raise UserError(
                    _('This record is already locked. Use "Reset PIN" to change the PIN.')
                )
            existing.set_pin(self.new_pin)
            existing.write({'notes': self.notes})
            pin = existing
        else:
            pin = Pin.create({
                'model_id': ir_model.id,
                'res_id': self.res_id,
                'res_name': self.res_name,
                'notes': self.notes,
            })
            pin.set_pin(self.new_pin)

        # Log
        self.env['record.security.log'].sudo().create({
            'model_id': ir_model.id,
            'res_id': self.res_id,
            'res_name': self.res_name,
            'user_id': self.env.user.id,
            'access_type': 'lock',
            'success': True,
        })

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('Record "%s" has been locked with a PIN.') % self.res_name,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
