"""Small helpers shared by the Coretax exports and the import."""

from base64 import b64encode

from odoo.tools.float_utils import float_round


def whole(amount):
    """``amount`` in whole rupiah, halves away from zero."""
    return float_round(amount, precision_digits=0, rounding_method="HALF-UP")


def digits(value):
    return "".join(char for char in (value or "") if char.isdigit())


def escape(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def download_action(env, name, content):
    attachment = env["ir.attachment"].create(
        {"name": name, "datas": b64encode(content.encode()), "mimetype": "application/xml"},
    )
    return {"type": "ir.actions.act_url", "url": f"/web/content/{attachment.id}?download=true", "target": "self"}
