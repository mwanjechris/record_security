import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Track which model classes have already been patched to avoid double-patching.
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
        help='When enabled, access to this record is logged whenever it is opened while locked.',
    )
    require_pin_to_write = fields.Boolean(
        string='Require PIN to Edit',
        default=True,
        help='When enabled, write attempts on locked records are blocked until a PIN is entered.',
    )
    session_timeout_minutes = fields.Integer(
        string='Session Timeout (minutes)',
        default=60,
        help='How long an unlock session remains valid. 0 = unlimited.',
    )
    pin_count = fields.Integer(compute='_compute_pin_count', string='Locked Records')
    log_count = fields.Integer(compute='_compute_log_count', string='Log Entries')

    _sql_constraints = [
        ('unique_model', 'UNIQUE(model_id)', 'A security configuration already exists for this model.'),
    ]

    # ------------------------------------------------------------------ #
    #  Computed fields                                                      #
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
                self._apply_write_patch(rec.model_name)
                self._ensure_server_actions(rec)
        return records

    def write(self, vals):
        result = super().write(vals)
        for rec in self:
            if rec.active and rec.model_name:
                self._apply_write_patch(rec.model_name)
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
                self._apply_write_patch(cfg.model_name)

    # ------------------------------------------------------------------ #
    #  Write-patch logic                                                    #
    # ------------------------------------------------------------------ #

    @api.model
    def _apply_write_patch(self, model_name: str):
        """Monkey-patch model_name.write() to enforce PIN lock on locked records."""
        global _patched_models
        if model_name in _patched_models:
            return
        if model_name not in self.env.registry:
            _logger.warning('Record Security: model %s not in registry, skipping patch.', model_name)
            return

        model_cls = self.env.registry[model_name]
        original_write = model_cls.write

        def write_with_pin_check(model_self, vals):
            env = model_self.env
            # Superuser and PIN managers bypass all locks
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

                # Block and log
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

        model_cls.write = write_with_pin_check
        _patched_models.add(model_name)
        _logger.info('Record Security: patched write on %s', model_name)

    # ------------------------------------------------------------------ #
    #  Server-action management                                             #
    # ------------------------------------------------------------------ #

    def _ensure_server_actions(self, config):
        """Create Lock / Unlock server actions bound to config.model_id's form."""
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
        """Remove bound server actions for a deactivated / deleted config."""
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
