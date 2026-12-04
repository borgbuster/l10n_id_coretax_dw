from xml.etree import ElementTree

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import CoretaxCommon
from . import test_coretax_pph21 as pph21


@tagged("post_install", "-at_install")
class TestEpayslip(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.with_context(no_vat_validation=True).country_id = cls.env.ref("base.id")
        cls.company.with_context(no_vat_validation=True).vat = "0029482015507000"
        cls.env.user.group_ids |= cls.env.ref("hr_payroll.group_hr_payroll_manager")
        cls.structure = cls.env.ref("l10n_id_hr_payroll.hr_payroll_structure_id_employee_salary")
        cls.gross_rule = cls.structure.rule_ids.filtered(lambda rule: rule.code == "GROSS")[:1]
        cls.indonesia = cls.env.ref("base.id")

    _employee = pph21.TestCoretaxPph21._employee
    _slip = pph21.TestCoretaxPph21._slip
    _line = pph21.TestCoretaxPph21._line
    _xml = pph21.TestCoretaxPph21._xml

    def _docs(self, employee):
        return self.env["l10n_id.epayslip"].search([("employee_id", "=", employee.id)], order="date, id")

    def test_one_record_per_month_follows_the_payslips(self):
        employee = self._employee("Monthly")
        first = self._slip(employee, confirm=False)
        self.assertFalse(self._docs(employee))
        first.write({"state": "validated", "done_date": fields.Datetime.now()})
        doc = self._docs(employee)
        self.assertRecordValues(doc, [{
            "form": "bpmp", "state": "not_filed", "gross": 7000000, "rate": 1.25, "amount": 87500,
            "tax_certificate": "DTP", "dtp_amount": 87500, "due": 0,
        }])
        second = self._slip(employee, gross=5000000)
        self.assertEqual(self._docs(employee), doc)
        self.assertRecordValues(doc, [{"gross": 12000000, "tax_certificate": "N/A", "due": 480000}])
        self.assertEqual(doc.slip_ids, first | second)
        second.write({"state": "draft"})
        self.assertEqual(doc.gross, 7000000)
        first.write({"state": "cancel"})
        self.assertFalse(self._docs(employee))

    def test_filed_is_locked_and_flagged(self):
        employee = self._employee("Filed")
        slip = self._slip(employee)
        doc = self._docs(employee)
        with self.assertRaisesRegex(UserError, "Coretax ID"):
            doc.action_file()
        doc.coretax_number = "BPMP-1"
        doc.action_file()
        with self.assertRaisesRegex(UserError, "filed e-Payslip"):
            slip.write({"state": "draft"})
        extra = self._slip(employee, gross=1000000)
        self.assertTrue(doc.needs_amendment)
        self.assertEqual((doc.gross, doc.slip_ids), (7000000, slip))
        self.assertEqual(self._docs(employee), doc)
        with self.assertRaisesRegex(UserError, "Reopen it"):
            doc.tax_object = "21-100-02"
        doc.action_reopen()
        self.assertRecordValues(doc, [{"state": "not_filed", "needs_amendment": False, "gross": 8000000}])
        self.assertEqual(doc.slip_ids, slip | extra)

    def test_cancelled_is_not_revived_by_the_report(self):
        employee = self._employee("Cancelled")
        slip = self._slip(employee)
        doc = self._docs(employee)
        doc.action_cancel()
        self.env["l10n_id.epayslip"]._l10n_id_sync(slip, revive=False)
        self.assertEqual(self._docs(employee), doc)
        slip.action_l10n_id_generate_epayslip()
        self.assertEqual(self._docs(employee).mapped("state"), ["cancelled", "not_filed"])
        with self.assertRaisesRegex(UserError, "cannot be restored"):
            doc.action_reset()

    def test_bpa1_of_december(self):
        employee = self._employee("Annual")
        for month, last in ((10, 31), (11, 30)):
            self._slip(employee, date_from=f"2026-{month}-01", date_to=f"2026-{month}-{last}",
                       BASIC=6900000, BPJS_JKM=100000, DED_JHT=-140000)
        self._slip(employee, gross=14100000, date_from="2026-12-01", date_to="2026-12-31",
                   BASIC=7000000, BPJS_JKM=100000, DED_JHT=-140000, THR=6000000, PPH21=-300000)
        doc = self._docs(employee)[-1]
        self.assertRecordValues(doc, [{
            "form": "bpa1", "month_start": 10, "withholding_status": "PartialYear", "salary": 20800000,
            "insurance": 300000, "bonus_thr": 6000000, "other_benefit": 1000000, "gross": 28100000,
            "pension": 420000, "prior_tax": 175000, "amount": 300000, "due": 300000,
        }])
        doc.other_benefit = 2000000
        self.assertEqual(doc.gross, 29100000)
        root = ElementTree.fromstring(self._xml(doc.action_export_xml()).encode())
        self.assertEqual(root.tag, "A1Bulk")
        row = root.find("ListOfA1/A1")
        self.assertEqual([child.tag for child in row], [
            "WorkForSecondEmployer", "TaxPeriodMonthStart", "TaxPeriodMonthEnd", "TaxPeriodYear", "CounterpartOpt",
            "CounterpartPassport", "CounterpartTin", "TaxExemptOpt", "StatusOfWithholding", "CounterpartPosition",
            "TaxObjectCode", "NumberOfMonths", "SalaryPensionJhtTht", "GrossUpOpt", "IncomeTaxBenefit",
            "OtherBenefit", "Honorarium", "InsurancePaidByEmployer", "Natura", "TantiemBonusThr",
            "PensionContributionJhtThtFee", "Zakat", "PrevWhTaxSlip", "TaxCertificate", "Article21IncomeTax",
            "IDPlaceOfBusinessActivity", "WithholdingDate",
        ])
        self.assertEqual(row.findtext("Article21IncomeTax"), "175000")
        self.assertEqual(row.findtext("IDPlaceOfBusinessActivity"), "0029482015507000000000")
        november = self._docs(employee)[-2]
        with self.assertRaisesRegex(UserError, "separately"):
            (doc | november).action_export_xml()

    def test_report_lists_payslips_for_payroll_users_only(self):
        employee = self._employee("Reported")
        self._slip(employee, gross=12000000)
        report = self.env.ref("l10n_id_coretax_dw.report_ebukti")
        previous = {"date": {"mode": "range", "filter": "custom", "date_from": "2026-11-01", "date_to": "2026-11-30"}}
        names = [line["name"] for line in report._get_lines(report.get_options(previous))]
        self.assertTrue(any("Reported" in name for name in names))
        accountant = new_test_user(
            self.env, "accountant_only", groups="account.group_account_manager",
            company_id=self.company.id, company_ids=[Command.set(self.company.ids)])
        report = report.with_user(accountant).with_company(self.company)
        names = [line["name"] for line in report._get_lines(report.get_options(previous))]
        self.assertFalse(any("Reported" in name for name in names))
        self.assertTrue(any("payroll access" in name for name in names))
