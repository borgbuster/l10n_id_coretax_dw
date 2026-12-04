from odoo import fields, models


class CoretaxObject(models.Model):
    _name = "l10n_id.coretax.object"
    _description = "Coretax Object Code"
    _order = "code, id"
    _rec_names_search = ["name", "code"]  # noqa: RUF012

    name = fields.Char("Object code (as shown)", required=True)
    code = fields.Char(required=True, index=True)
    rate = fields.Float("Rate %")
    tax = fields.Selection([("pph23", "PPh 23"), ("pph42", "PPh 4(2)")])
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint("unique(code)", "This Coretax object code already exists.")


class ResPartner(models.Model):
    _inherit = "res.partner"

    coretax_object_id = fields.Many2one(
        "l10n_id.coretax.object", "Coretax Object Code", ondelete="set null",
    )


class ProductTemplate(models.Model):
    _inherit = "product.template"

    coretax_object_id = fields.Many2one(
        "l10n_id.coretax.object",
        "Coretax Object Code",
        ondelete="set null",
        help="Default withholding object code for this service on vendor bills.",
    )
