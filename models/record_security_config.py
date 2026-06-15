import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Track models already patched to avoid re-patching on every config change.
# Patches are "smart" — they read config at call-time, so one patch per model
# handles both flags (require_pin_to_read / require_pin_to_write).
_patched_models: set[str] = set()


class RecordSecurityConfig(models.Model):
    _name = 'record.security.config'
    _description = 'Record Security Configuration'
    _order = 'is_preconfigured desc, name'

    name = fields.Char(required=True)
    model_id = fields.Many2one(
        'ir.model', string='Model', required=True, ondelete='cascade',
    )
    model_name = fields.Char(
        related='model_id.model', string='Technical Name', store=True, readonly=True,
    )
    active = fields.Boolean(default=True)
    is_preconfigured = fields.Boolean(
        string='Pre-configured Example', default=False, readonly=True,
        help='Provided as an example. Activate and customise as needed.',
    )
    description = fields.Text()
    require_pin_to_read = fields.Boolean(
        string='Require PIN to View',
        default=False,
        help=(
            'When enabled, opening a locked record is blocked until the user enters the PIN. '
            'When disabled, locked records can still be viewed but all access is logged.'
        ),
    )
    require_pin_to_write = fields.Boolean(
        string='Require PIN to Edit',
        default=True,
        help='When enabled, write attempts on locked records are blocked until a PIN is entered.',
    )
    session_timeout_minutes = fields.Integer(
        string='Session Timeout (minutes)',
        default=60,
        help='How long an unlock session stays valid. 0 = no expiry.',
    )
    pin_count = fields.Integer(compute='_compute_pin_count', string='Locked Records')
    log_count = fields.Integer(compute='_compute_log_count', string='Log Entries')

    _sql_constraints = [
        ('unique_model', 'UNIQUE(model_id)', 'A security configuration already exists for this model.'),
    ]

    # ------------------------------------------------------------------ #
    #  Computed                                                             #
    # ------------------------------------------------------------------ #

    def _compute_pin_count(self):
        for cfg in self:
            cfg.pin_count = self.env['record.security.pin'].search_count([
                ('model_name', '=', cfg.model_name),
                ('is_locked', '=', True),
            ])

    def _compute_log_count(self):
        for cfg in self:
            cfg.log_count = self.env['record.security.log'].search_count([
                ('model_name', '=', cfg.model_name),
            ])

    # ------------------------------------------------------------------ #
    #  Actions                                                              #
    # ------------------------------------------------------------------ #

    def action_view_locked_records(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Locked Records — %s') % self.name,
            'res_model': 'record.security.pin',
            'view_mode': 'list,form',
            'domain': [('model_name', '=', self.model_name)],
            'context': {'default_model_name': self.model_name},
        }

    def action_view_logs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Access Logs — %s') % self.name,
            'res_model': 'record.security.log',
            'view_mode': 'list',
            'domain': [('model_name', '=', self.model_name)],
        }

    # ------------------------------------------------------------------ #
    #  ORM overrides                                                        #
    # ------------------------------------------------------------------ #

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            if rec.active and rec.model_name:
                self._apply_security_patch(rec.model_name)
                self._ensure_server_actions(rec)
        return records

    def write(self, vals):
        result = super().write(vals)
        for rec in self:
            if rec.active and rec.model_name:
                self._apply_security_patch(rec.model_name)
                self._ensure_server_actions(rec)
            elif not rec.active:
                self._remove_server_actions(rec)
        return result

    def unlink(self):
        for rec in self:
            self._remove_server_actions(rec)
        return super().unlink()

    # ------------------------------------------------------------------ #
    #  Registry hook — re-apply patches on every server start              #
    # ------------------------------------------------------------------ #

    def _register_hook(self):
        super()._register_hook()
        configs = self.env['record.security.config'].sudo().search([('active', '=', True)])
        for cfg in configs:
            if cfg.model_name:
                self._apply_security_patch(cfg.model_name)

    # ------------------------------------------------------------------ #
    #  Core patch logic                                                     #
    # ------------------------------------------------------------------ #

    @api.model
    def _apply_security_patch(self, model_name: str):
        """
        Monkey-patch read() and write() on model_name to enforce PIN locks.

        Both patches are applied at once and read config flags at call-time,
        so there's no need to re-patch when admin changes the flags.
        """
        global _patched_models
        if model_name in _patched_models:
            return
        if model_name not in self.env.registry:
            _logger.warning('Record Security: model %s not in registry, skipping.', model_name)
            return

        model_cls = self.env.registry[model_name]
        original_write = model_cls.write
        original_read = model_cls.read

        # ---- read patch ------------------------------------------------
        def read_with_pin_check(model_self, fields=None, **kwargs):
            env = model_self.env

            if not env.su and not env.user.has_group('record_security.group_pin_manager'):
                cfg = env['record.security.config'].sudo().search([
                    ('model_name', '=', model_self._name),
                    ('active', '=', True),
                ], limit=1)

                if cfg and model_self.ids:
                    locked_pins = env['record.security.pin'].sudo().search([
                        ('model_name', '=', model_self._name),
                        ('res_id', 'in', model_self.ids),
                        ('is_locked', '=', True),
                    ])
                    locked_ids = set(locked_pins.mapped('res_id'))

                    if locked_ids:
                        ir_model = env['ir.model'].sudo().search(
                            [('model', '=', model_self._name)], limit=1,
                        )

                        for record in model_self:
                            if record.id not in locked_ids:
                                continue

                            session = env['record.security.session'].sudo().search([
                                ('user_id', '=', env.user.id),
                                ('model_name', '=', record._name),
                                ('res_id', '=', record.id),
                                ('is_valid', '=', True),
                            ], limit=1)

                            if session:
                                # Logged view after successful unlock
                                env['record.security.log'].sudo().create({
                                    'model_id': ir_model.id,
                                    'res_id': record.id,
                                    'res_name': str(record.id),
                                    'user_id': env.user.id,
                                    'access_type': 'view',
                                    'success': True,
                                })
                            elif cfg.require_pin_to_read:
                                # Block and log the failed attempt
                                env['record.security.log'].sudo().create({
                                    'model_id': ir_model.id,
                                    'res_id': record.id,
                                    'res_name': str(record.id),
                                    'user_id': env.user.id,
                                    'access_type': 'failed',
                                    'success': False,
                                    'notes': 'View blocked — PIN required.',
                                })
                                raise UserError(_(
                                    "Record (ID: %(rid)s) in '%(model)s' is PIN locked and "
                                    "cannot be viewed without a PIN.\n\n"
                                    "Go to:  Record Security → Quick Unlock  to enter the PIN,\n"
                                    "or ask a PIN Manager for access."
                                ) % {'rid': record.id, 'model': model_self._name})
                            else:
                                # View-only logging (PIN not required to view, just audit)
                                env['record.security.log'].sudo().create({
                                    'model_id': ir_model.id,
                                    'res_id': record.id,
                                    'res_name': str(record.id),
                                    'user_id': env.user.id,
                                    'access_type': 'view',
                                    'success': True,
                                    'notes': 'Viewed while locked (PIN not required to view).',
                                })

            return original_read(model_self, fields, **kwargs)

        # ---- write patch -----------------------------------------------
        def write_with_pin_check(model_self, vals):
            env = model_self.env

            if env.su or env.user.has_group('record_security.group_pin_manager'):
                return original_write(model_self, vals)

            cfg = env['record.security.config'].sudo().search([
                ('model_name', '=', model_self._name),
                ('active', '=', True),
                ('require_pin_to_write', '=', True),
            ], limit=1)
            if not cfg:
                return original_write(model_self, vals)

            ir_model = env['ir.model'].sudo().search(
                [('model', '=', model_self._name)], limit=1,
            )

            for record in model_self:
                pin = env['record.security.pin'].sudo().search([
                    ('model_name', '=', record._name),
                    ('res_id', '=', record.id),
                    ('is_locked', '=', True),
                ], limit=1)
                if not pin:
                    continue

                session = env['record.security.session'].sudo().search([
                    ('user_id', '=', env.user.id),
                    ('model_name', '=', record._name),
                    ('res_id', '=', record.id),
                    ('is_valid', '=', True),
                ], limit=1)
                if session:
                    env['record.security.log'].sudo().create({
                        'model_id': ir_model.id,
                        'res_id': record.id,
                        'res_name': record.display_name,
                        'user_id': env.user.id,
                        'access_type': 'edit',
                        'success': True,
                    })
                    continue

                env['record.security.log'].sudo().create({
                    'model_id': ir_model.id,
                    'res_id': record.id,
                    'res_name': record.display_name,
                    'user_id': env.user.id,
                    'access_type': 'write_blocked',
                    'success': False,
                })
                raise UserError(_(
                    "Record '%s' is PIN locked.\n\n"
                    "Use Actions → Unlock Record to enter the PIN and gain write access."
                ) % record.display_name)

            return original_write(model_self, vals)

        # ---- apply both patches ----------------------------------------
        model_cls.read = read_with_pin_check
        model_cls.write = write_with_pin_check
        _patched_models.add(model_name)
        _logger.info('Record Security: patched read+write on %s', model_name)

    # ------------------------------------------------------------------ #
    #  Server-action management                                             #
    # ------------------------------------------------------------------ #

    def _ensure_server_actions(self, config):
        ServerAction = self.env['ir.actions.server']
        model_id = config.model_id.id

        for action_name, wizard_model in [
            ('Lock Record with PIN', 'record.lock.wizard'),
            ('Unlock Record', 'record.pin.unlock.wizard'),
            ('Reset PIN (Manager)', 'record.pin.reset.wizard'),
        ]:
            exists = ServerAction.search([
                ('model_id', '=', model_id),
                ('binding_model_id', '=', model_id),
                ('name', '=', action_name),
            ], limit=1)
            if exists:
                continue
            ServerAction.create({
                'name': action_name,
                'model_id': model_id,
                'binding_model_id': model_id,
                'binding_view_types': 'form',
                'state': 'code',
                'code': (
                    "if records:\n"
                    "    action = {\n"
                    "        'type': 'ir.actions.act_window',\n"
                    f"        'name': '{action_name}',\n"
                    f"        'res_model': '{wizard_model}',\n"
                    "        'view_mode': 'form',\n"
                    "        'target': 'new',\n"
                    "        'context': {\n"
                    "            'default_model_name': records._name,\n"
                    "            'default_res_id': records[0].id,\n"
                    "            'default_res_name': records[0].display_name,\n"
                    "        },\n"
                    "    }\n"
                ),
            })

    def _remove_server_actions(self, config):
        model_id = config.model_id.id
        self.env['ir.actions.server'].search([
            ('model_id', '=', model_id),
            ('binding_model_id', '=', model_id),
            ('name', 'in', [
                'Lock Record with PIN',
                'Unlock Record',
                'Reset PIN (Manager)',
            ]),
        ]).unlink()
