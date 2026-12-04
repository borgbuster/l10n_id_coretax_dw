"""Small helpers shared by the Coretax exports and the import."""

from base64 import b64encode


def digits(value):
    return "".join(char for char in (value or "") if char.isdigit())


def escape(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def download_action(env, name, content):
    attachment = env["ir.attachment"].create(
        {"name": name, "datas": b64encode(content.encode()), "mimetype": "application/xml"},
    )
    return {"type": "ir.actions.act_url", "url": f"/web/content/{attachment.id}?download=true", "target": "self"}
