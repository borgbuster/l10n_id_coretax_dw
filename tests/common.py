from odoo import Command

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class CoretaxCommon(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref("account.group_account_manager")
        cls.company = cls.env.company
        cls.company.vat = "0012345678901234"

    def assertHeadings(self, report, options):
        """The screen takes the column headings from the cells of the first line."""
        first = report._get_lines(options)[0]
        self.assertEqual([cell.get("expression_label") for cell in first["columns"]],
                         [column["expression_label"] for column in options["columns"]])

    @classmethod
    def _account(cls, code, account_type, name=None):
        account = cls.env["account.account"].search(
            [("code", "=", code), ("company_ids", "in", cls.env.company.id)], limit=1)
        return account or cls.env["account.account"].create(
            {"code": code, "name": name or code, "account_type": account_type})

    @classmethod
    def _tax(cls, name, amount, use, account):
        repartition = [
            Command.create({"repartition_type": "base"}),
            Command.create({"repartition_type": "tax", "account_id": account.id}),
        ]
        return cls.env["account.tax"].create({
            "name": name, "amount": amount, "type_tax_use": use,
            "invoice_repartition_line_ids": repartition,
            "refund_repartition_line_ids": [
                Command.create({"repartition_type": "base"}),
                Command.create({"repartition_type": "tax", "account_id": account.id}),
            ],
        })

    @classmethod
    def _enable_ebukti(cls, tax, ebukti_type="bppu", **values):
        tax.write({"l10n_id_ebukti": True, "l10n_id_ebukti_type": ebukti_type, **values})
        return tax

    @classmethod
    def _move(cls, move_type, day, partner, price, tax, account=None):
        line = {"name": "line", "quantity": 1, "price_unit": price, "tax_ids": [Command.set(tax.ids)]}
        if account:
            line["account_id"] = account.id
        move = cls.env["account.move"].create({
            "move_type": move_type, "invoice_date": day, "date": day, "partner_id": partner.id,
            "invoice_line_ids": [Command.create(line)],
        })
        move.action_post()
        return move
