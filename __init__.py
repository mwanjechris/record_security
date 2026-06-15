from . import models
from . import wizards


def post_init_hook(env):
    """Create pre-configured (inactive) examples for common models."""
    IrModel = env['ir.model']
    Config = env['record.security.config']

    preconfigured = [
        {
            'name': 'Manufacturing Orders',
            'model': 'mrp.production',
            'description': (
                'EXAMPLE — Lock manufacturing orders to prevent unauthorized changes '
                'to in-progress or completed production records.'
            ),
        },
        {
            'name': 'Bills of Materials',
            'model': 'mrp.bom',
            'description': (
                'EXAMPLE — Protect bills of materials from unauthorized modifications '
                'that could affect production costs and processes.'
            ),
        },
        {
            'name': 'Product Profiles',
            'model': 'product.template',
            'description': (
                'EXAMPLE — Lock product profiles to prevent unauthorized changes '
                'to pricing, specifications, or supplier configurations.'
            ),
        },
        {
            'name': 'Partners & Customers',
            'model': 'res.partner',
            'description': (
                'EXAMPLE — Secure partner/customer records to prevent unauthorized '
                'changes to contact details, payment terms, or credit limits.'
            ),
        },
    ]

    for item in preconfigured:
        model = IrModel.search([('model', '=', item['model'])], limit=1)
        if model and not Config.search([('model_id', '=', model.id)], limit=1):
            Config.create({
                'name': item['name'],
                'model_id': model.id,
                'is_preconfigured': True,
                'description': item['description'],
                'active': False,
            })
