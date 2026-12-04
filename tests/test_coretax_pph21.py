from base64 import b64decode

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models import coretax_pph21_ter as ter
from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestCoretaxPph21(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.with_context(no_vat_validation=True).country_id = cls.env.ref("base.id")
        cls.env.user.group_ids |= cls.env.ref("hr_payroll.group_hr_payroll_manager")
        cls.structure = cls.env.ref("l10n_id_hr_payroll.hr_payroll_structure_id_employee_salary")
        cls.gross_rule = cls.structure.rule_ids.filtered(lambda rule: rule.code == "GROSS")[:1]
        cls.indonesia = cls.env.ref("base.id")

    def _employee(self, name, **values):
        return self.env["hr.employee"].create({
            "name": name, "company_id": self.company.id, "country_id": self.indonesia.id,
            "identification_id": "5315010101900001", "job_title": "Waiter", "l10n_id_kode_ptkp": "tk0",
            "date_version": "2026-01-01", "contract_date_start": "2026-01-01", "wage": 7000000, **values,
        })

    def _slip(self, employee, gross=7000000, date_from="2026-11-01", date_to="2026-11-30", confirm=True, **amounts):
        slip = self.env["hr.payslip"].create({
            "name": f"slip {employee.name}", "employee_id": employee.id, "version_id": employee.version_id.id,
            "struct_id": self.structure.id, "date_from": date_from, "date_to": date_to,
        })
        slip.line_ids.unlink()
        for code, amount in {"GROSS": gross, **amounts}.items():
            self._line(slip, code, amount)
        if confirm:
            slip.write({"state": "validated", "done_date": fields.Datetime.now()})
        return slip

    def _line(self, slip, code, amount):
        rule = self.structure.rule_ids.filtered(lambda rule: rule.code == code)[:1] or self.gross_rule.copy(
            {"code": code, "name": code, "struct_id": self.structure.id})
        self.env["hr.payslip.line"].create({
            "slip_id": slip.id, "salary_rule_id": rule.id, "name": code, "amount": amount,
            "quantity": 1, "rate": 100, "total": amount,
        })

    def _export(self, date_from="2026-11-01", date_to="2026-11-30"):
        report = self.env.ref("l10n_id_coretax_dw.report_pph_21_25")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": date_from, "date_to": date_to}})
        self.assertIn("action_export_pph21_xml", [button.get("action") for button in options["buttons"]])
        return report.dispatch_report_action(options, "action_export_pph21_xml")

    def _xml(self, action):
        attachment = self.env["ir.attachment"].browse(int(action["url"].split("/")[3].split("?")[0]))
        return b64decode(attachment.datas).decode()

    def test_rates(self):
        self.assertEqual(ter.rate_for("TK/0", 5400000), 0)
        self.assertEqual(ter.rate_for("TK/0", 7000000), 1.25)
        self.assertEqual(ter.rate_for("K/3", 2000000000), 34)

    def test_export_month(self):
        self._slip(self._employee("Resident One"))
        self._slip(self._employee("October Only"), date_from="2026-10-01", date_to="2026-10-31")
        self._slip(self._employee(
            "Foreign One", country_id=self.env.ref("base.in").id, passport_id="Z123", identification_id=False),
            gross=20000000)
        xml = self._xml(self._export())
        self.assertEqual(xml.count("<MmPayroll>"), 2)
        self.assertIn("<Gross>7000000</Gross>", xml)
        self.assertIn("<Rate>1.25</Rate>", xml)
        self.assertIn("<CounterpartOpt>Foreign</CounterpartOpt>", xml)
        self.assertIn("<CounterpartPassport>Z123</CounterpartPassport>", xml)
        self.assertIn("<WithholdingDate>2026-11-30</WithholdingDate>", xml)

    def test_leaver_left_out_and_named(self):
        self._slip(self._employee("Stays"))
        leaver = self._slip(self._employee("Leaves", contract_date_end="2026-11-15"))
        self.assertTrue(leaver.l10n_id_include_pkp_ptkp)
        action = self._export()
        self.assertEqual(action["tag"], "display_notification")
        self.assertIn("Leaves", action["params"]["message"])
        self.assertNotIn("Leaves", self._xml(action["params"]["next"]))

    def test_missing_data_is_listed(self):
        self._slip(self._employee("No Position", job_title=False))
        with self.assertRaisesRegex(UserError, "No Position: no job title"):
            self._export()

    def test_draft_payslips_are_named_not_exported(self):
        self._slip(self._employee("Confirmed"))
        self._slip(self._employee("Still Draft"), confirm=False)
        action = self._export()
        self.assertIn("Still Draft", action["params"]["message"])
        self.assertEqual(self._xml(action["params"]["next"]).count("<MmPayroll>"), 1)

    def test_one_month_only(self):
        with self.assertRaisesRegex(UserError, "single month"):
            self._export("2026-10-01", "2026-11-30")
