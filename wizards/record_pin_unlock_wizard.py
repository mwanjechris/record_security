from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class RecordPinUnlockWizard(models.TransientModel):
    """
    PIN entry wizard — two modes:

    1. Context mode: opened from Actions → Unlock Record on a specific form.
       model_id / res_id come pre-filled from context.

    2. Standalone (Quick Unlock) mode: opened from the Record Security menu.
       User selects the model and types in the record ID themselves.
       Use-case: require_pin_to_read blocks the form, so user can't reach Actions.
    """

    _name = 'record.pin.unlock.wizard'
    _description = 'Unlock Record — Enter PIN'

    model_id = fields.Many2one('ir.model', string='Model', required=True)
    model_name = fields.Char(
        compute='_compute_model_name', store=True, string='Technical Model',
    )
    res_id = fields.Integer(string='Record ID', required=True)
    res_name = fields.Char(string='Record Name')
    pin = fields.Char(string='PIN', required=True)
    is_standalone = fields.Boolean(default=False)
    is_locked = fields.Boolean(compute='_compute_is_locked')

    # ------------------------------------------------------------------ #
    #  Defaults & computes                                                  #
    # ------------------------------------------------------------------ #

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        model_name = ctx.get('default_model_name', '')
        if model_name:
            ir_model = self.env['ir.model'].sudo().search(
                [('model', '=', model_name)], limit=1,
            )
            if ir_model:
                res['model_id'] = ir_model.id
        else:
            res['is_standalone'] = True
        res['res_id'] = ctx.get('default_res_id', 0)
        res['res_name'] = ctx.get('default_res_name', '')
        return res

    @api.depends('model_id')
    def _compute_model_name(self):
        for wiz in self:
            wiz.model_name = wiz.model_id.model if wiz.model_id else False

    @api.depends('model_name', 'res_id')
    def _compute_is_locked(self):
        for wiz in self:
            if not wiz.model_name or not wiz.res_id:
                wiz.is_locked = False
                continue
            pin = self.env['record.security.pin'].sudo().search([
                ('model_name', '=', wiz.model_name),
                ('res_id', '=', wiz.res_id),
                ('is_locked', '=', True),
            ], limit=1)
            wiz.is_locked = bool(pin)

    # ------------------------------------------------------------------ #
    #  Action                                                               #
    # ------------------------------------------------------------------ #

    def action_unlock(self):
        self.ensure_one()
        if not self.model_name:
            raise UserError(_('Please select a model.'))
        if not self.res_id:
            raise UserError(_('Please enter a Record ID.'))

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
                    'message': _('Record (ID: %s) is not currently locked.') % self.res_id,
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        if not pin.verify_pin(self.pin):
            res_name = self.res_name or str(self.res_id)
            self.env['record.security.log'].sudo().create({
                'model_id': ir_model.id,
                'res_id': self.res_id,
                'res_name': res_name,
                'user_id': self.env.user.id,
                'access_type': 'failed',
                'success': False,
                'notes': 'Incorrect PIN entered.',
            })
            raise ValidationError(_('Incorrect PIN. Access denied.'))

        # Correct PIN — create session
        cfg = self.env['record.security.config'].sudo().search([
            ('model_name', '=', self.model_name),
            ('active', '=', True),
        ], limit=1)
        timeout = cfg.session_timeout_minutes if cfg else 60

        res_name = self.res_name or str(self.res_id)
        self.env['record.security.session'].sudo().create_session(
            self.model_name, self.res_id, res_name, timeout,
        )

        pin.write({
            'unlocked_by': self.env.user.id,
            'unlocked_date': fields.Datetime.now(),
        })

        self.env['record.security.log'].sudo().create({
            'model_id': ir_model.id,
            'res_id': self.res_id,
            'res_name': res_name,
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
                    'Record (ID: %(rid)s) unlocked for %(mins)s minutes. '
                    'You can now open it.'
                ) % {'rid': self.res_id, 'mins': timeout or '∞'},
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
