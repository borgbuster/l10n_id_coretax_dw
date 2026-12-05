"""e-Payslip: the PPh 21 document of one employee and month (BPMP), or of the employee's year (BPA1).

Like an e-Bukti it has no journal entry and no payment link. It follows the validated and paid payslips.
"""

from calendar import monthrange
from math import floor

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_date

from . import coretax_pph21_ter as ter
from .coretax_pph21 import DTP_LIMIT, TAX_OBJECT
from .coretax_tools import digits, download_action, escape

CONFIRMED_STATES = ("validated", "paid")
EPAYSLIP_STATES = [("not_filed", "Not filed"), ("filed", "Filed"), ("cancelled", "Cancelled")]
BPA1_COMPONENTS = (
    "salary", "income_tax_benefit", "other_benefit", "honorarium", "insurance", "natura", "bonus_thr",
)
BPA1_FIELDS = (*BPA1_COMPONENTS, "pension", "zakat", "prior_tax", "month_start", "withholding_status")
# What cannot change while an e-Payslip is filed.
FILED_FIELDS = (
    *BPA1_FIELDS, "amount", "coretax_number", "date", "dtp_amount", "employee_id", "form", "rate", "slip_gross",
    "slip_ids", "tax_certificate", "tax_object", "tax_status",
)


class L10nIdEpayslip(models.Model):
    _name = "l10n_id.epayslip"
    _description = "e-Payslip"
    _inherit = ["mail.thread"]
    _order = "date desc, employee_id, id desc"

    name = fields.Char("Number", required=True, readonly=True, copy=False, index=True, default="/")
    company_id = fields.Many2one("res.company", required=True, readonly=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    employee_id = fields.Many2one("hr.employee", required=True, readonly=True, index=True, ondelete="restrict")
    date = fields.Date("Tax Period", required=True, readonly=True, index=True, help="Last day of the tax month.")
    form = fields.Selection(
        [("bpmp", "BPMP (monthly)"), ("bpa1", "BPA1 (end of year or contract)")],
        "Coretax Form", required=True, readonly=True)
    slip_ids = fields.One2many("hr.payslip", "l10n_id_epayslip_id", "Payslips", readonly=True)
    state = fields.Selection(
        EPAYSLIP_STATES, "Status", required=True, default="not_filed", copy=False, tracking=True)
    coretax_number = fields.Char("Coretax ID", copy=False, tracking=True, index=True)
    needs_amendment = fields.Boolean(
        readonly=True, copy=False, tracking=True,
        help="A payslip of this period was confirmed after filing and is not in the filed figures.")
    tax_status = fields.Char("PTKP Status", readonly=True)
    tax_object = fields.Char("Object Code", required=True, default=TAX_OBJECT)
    tax_certificate = fields.Selection(
        [("N/A", "No facility"), ("DTP", "Borne by the government (DTP)"), ("ETC", "Other facility")],
        "Facility", required=True, default="N/A")
    slip_gross = fields.Monetary("Payslip Gross", readonly=True)
    gross = fields.Monetary("Gross Income", compute="_compute_gross", store=True)
    rate = fields.Float("TER %", readonly=True, aggregator=None)
    amount = fields.Monetary("PPh 21", help="BPMP: gross x TER. BPA1: PPh 21 on the last payslip of the year.")
    dtp_amount = fields.Monetary("Borne by Government")
    due = fields.Monetary("PPh 21 Due", compute="_compute_due", store=True)
    slip_tax = fields.Monetary("PPh 21 on Payslips", readonly=True)

    # BPA1
    month_start = fields.Integer("First Month")
    withholding_status = fields.Selection(
        [("FullYear", "Full year"), ("PartialYear", "Part of the year"), ("Annualized", "Annualised")])
    salary = fields.Monetary("Salary")
    income_tax_benefit = fields.Monetary("PPh 21 Allowance")
    other_benefit = fields.Monetary("Other Allowances and Overtime")
    honorarium = fields.Monetary("Honorarium")
    insurance = fields.Monetary("Insurance Paid by Employer")
    natura = fields.Monetary("Benefits in Kind")
    bonus_thr = fields.Monetary("THR, Bonus and Tantiem")
    pension = fields.Monetary("Pension / JHT Paid by Employee")
    zakat = fields.Monetary("Zakat / Religious Donations")
    prior_tax = fields.Monetary("PPh 21 on Earlier BPMP")

    @api.depends("form", "slip_gross", *BPA1_COMPONENTS)
    def _compute_gross(self):
        for doc in self:
            doc.gross = sum(doc[name] for name in BPA1_COMPONENTS) if doc.form == "bpa1" else doc.slip_gross

    @api.depends("amount", "dtp_amount")
    def _compute_due(self):
        for doc in self:
            doc.due = doc.amount - doc.dtp_amount

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].with_company(vals.get("company_id")).next_by_code(
                    "l10n_id.epayslip", sequence_date=vals.get("date")) or "/"
        return super().create(vals_list)

    def write(self, vals):
        filed = self.filtered(lambda doc: doc.state == "filed")
        if filed and not self.env.su:
            if "state" in vals and vals["state"] != "filed":
                self._l10n_id_check_manager()
            elif any(name in vals for name in FILED_FIELDS):
                raise UserError(self.env._("%s is filed. Reopen it before changing it.", filed[0].name))
        return super().write(vals)

    @api.constrains("state", "coretax_number")
    def _check_filed_has_coretax_number(self):
        missing = self.filtered(lambda doc: doc.state == "filed" and not doc.coretax_number)
        if missing:
            raise ValidationError(self.env._("Enter the Coretax ID first: %s", ", ".join(missing.mapped("name"))))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_filed(self):
        if self.filtered(lambda doc: doc.state == "filed"):
            raise UserError(self.env._("A filed e-Payslip cannot be deleted."))

    def _l10n_id_check_manager(self):
        if not (self.env.su or self.env.user.has_group("hr_payroll.group_hr_payroll_manager")):
            raise UserError(self.env._("Only a Payroll manager can reopen a filed e-Payslip."))

    # ------------------------------------------------------------------ following the payslips

    @api.model
    def _l10n_id_keys(self, slips):
        """The ``(employee, NPWP company, month end)`` of the Indonesian payslips among ``slips``."""
        keys = set()
        for slip in slips.sudo():
            if slip.company_id.country_id.code == "ID" and slip.date_to:
                last = slip.date_to.replace(day=monthrange(slip.date_to.year, slip.date_to.month)[1])
                keys.add((slip.employee_id.id, slip.company_id.root_id.id, last))
        return keys

    @api.model
    def _l10n_id_slips(self, employee_id, root_id, date_from, date_to):
        return self.env["hr.payslip"].sudo().search(
            [
                ("employee_id", "=", employee_id), ("company_id", "child_of", root_id),
                ("date_to", ">=", date_from), ("date_to", "<=", date_to), ("state", "in", CONFIRMED_STATES),
            ],
            order="date_to, id",
        )

    @api.model
    def _l10n_id_sync(self, slips, revive=True):
        """Create, rebuild or remove the e-Payslips of the months touched by ``slips``.

        A filed e-Payslip keeps its figures and is only flagged. ``revive=False`` leaves a month alone whose
        e-Payslip was cancelled by hand.
        """
        docs = self.browse()
        model = self.sudo()
        for employee_id, root_id, last in sorted(self._l10n_id_keys(slips)):
            current = model._l10n_id_slips(employee_id, root_id, last.replace(day=1), last)
            found = model.search([
                ("employee_id", "=", employee_id), ("company_id", "child_of", root_id), ("date", "=", last),
            ])
            doc = found.filtered(lambda doc: doc.state != "cancelled")[:1]
            if doc.state == "filed":
                amend = bool(current - doc.slip_ids)
                if amend != doc.needs_amendment:
                    doc.needs_amendment = amend
                    if amend:
                        doc.message_post(body=self.env._(
                            "Confirmed after filing: %s", ", ".join((current - doc.slip_ids).mapped("name"))))
            elif not current:
                if doc:
                    doc.slip_ids.l10n_id_epayslip_id = False
                    doc.unlink()
                    doc = model.browse()
            elif doc:
                if doc.slip_ids != current:
                    doc._l10n_id_rebuild(current, last)
            elif revive or not found:
                doc = model.create({
                    "company_id": current[-1].company_id.id, "employee_id": employee_id, "date": last,
                    "form": "bpmp",
                })
                doc._l10n_id_rebuild(current, last)
            docs |= doc
        return self.browse(docs.ids)

    def _l10n_id_rebuild(self, slips, last):
        self.ensure_one()
        (self.slip_ids - slips).l10n_id_epayslip_id = False
        slips.l10n_id_epayslip_id = self
        self.write(self._l10n_id_values(slips, last))

    def action_refresh(self):
        for doc in self.filtered(lambda doc: doc.state == "not_filed"):
            slips = doc._l10n_id_slips(
                doc.employee_id.id, doc.company_id.root_id.id, doc.date.replace(day=1), doc.date)
            if not slips:
                raise UserError(self.env._("%s has no confirmed payslip left.", doc.name))
            doc.sudo()._l10n_id_rebuild(slips, doc.date)

    @api.model
    def _l10n_id_total(self, slips, *codes):
        return round(sum(slips.line_ids.filtered(lambda line: line.code in codes).mapped("total")))

    @api.model
    def _l10n_id_monthly(self, slips):
        """The BPMP figures of one employee's payslips of one month."""
        odoo_gross = self._l10n_id_total(slips, "GROSS")
        gross = odoo_gross + self._l10n_id_total(slips, "PPH21_PAY")
        status = ter.PTKP.get(slips[-1].version_id.l10n_id_kode_ptkp or "")
        rate = ter.rate_for(status, gross) if status and gross > 0 else 0
        amount = floor(round(gross * rate / 100, 4)) if gross > 0 else 0
        certificate = "N/A" if odoo_gross > DTP_LIMIT else "DTP"
        return {
            "tax_status": status or False, "slip_gross": gross, "rate": rate, "amount": amount,
            "tax_certificate": certificate, "dtp_amount": amount if certificate == "DTP" else 0,
        }

    def _l10n_id_values(self, slips, last):
        handler = self.env["l10n_id.pph21.report.handler"]
        values = {
            "company_id": slips[-1].company_id.id,
            "slip_tax": -self._l10n_id_total(slips, "PPH21"),
            **self._l10n_id_monthly(slips),
        }
        if not any(handler._coretax_pph21_needs_bpa1(slip) for slip in slips):
            return {**values, "form": "bpmp", **dict.fromkeys(BPA1_FIELDS, False)}
        return {**values, "form": "bpa1", "rate": 0, **self._l10n_id_annual(slips, last)}

    def _l10n_id_annual(self, final_slips, last):
        """The BPA1 figures: the employee's confirmed payslips from January to the final month."""
        root = final_slips[-1].company_id.root_id
        year = self._l10n_id_slips(self.employee_id.id, root.id, last.replace(month=1, day=1), last)
        total = self._l10n_id_total
        salary = total(year, "BASIC")
        benefit = total(year, "PPH21_PAY")
        insurance = total(year, "BPJS_JKK", "BPJS_JKM", "BPJS_Kesehatan")
        bonus = total(year, "THR", "BONUS")
        other = total(year, "GROSS") + benefit - salary - benefit - insurance - bonus
        if other < 0:
            salary, other = salary + other, 0
        start = min(year.mapped("date_to")).month
        prior = 0
        for month in range(start, last.month):
            end = last.replace(month=month, day=monthrange(last.year, month)[1])
            filed = self.sudo().search([
                ("employee_id", "=", self.employee_id.id), ("company_id", "child_of", root.id),
                ("date", "=", end), ("state", "=", "filed"),
            ], limit=1)
            slips = year.filtered(lambda slip, month=month: slip.date_to.month == month)
            if filed:
                prior += filed.amount
            elif slips:
                prior += self._l10n_id_monthly(slips)["amount"]
        # On the final payslip PPh 21 is a deduction (negative line); a refund shows as a negative amount.
        amount = -total(final_slips, "PPH21")
        dtp = total(final_slips, "PPH21_DTP")
        return {
            "month_start": start,
            "withholding_status": "FullYear" if start == 1 and last.month == 12 else "PartialYear",
            "salary": salary, "income_tax_benefit": benefit, "other_benefit": other, "honorarium": 0,
            "insurance": insurance, "natura": 0, "bonus_thr": bonus,
            "pension": -total(year, "DED_JHT", "DED_JP", "JHT", "JP"), "zakat": 0, "prior_tax": prior,
            "amount": amount, "dtp_amount": dtp, "tax_certificate": "DTP" if dtp else "N/A",
        }

    # ------------------------------------------------------------------ status

    def action_file(self):
        docs = self.filtered(lambda doc: doc.state == "not_filed")
        missing = docs.filtered(lambda doc: not doc.coretax_number)
        if missing:
            raise UserError(self.env._("Enter the Coretax ID first: %s", ", ".join(missing.mapped("name"))))
        docs.write({"state": "filed"})

    def action_reopen(self):
        self._l10n_id_check_manager()
        filed = self.filtered(lambda doc: doc.state == "filed")
        if not filed:
            raise UserError(self.env._("None of the selected e-Payslips is filed."))
        filed.write({"state": "not_filed", "coretax_number": False, "needs_amendment": False})
        self._l10n_id_sync(filed.sudo().slip_ids)

    def action_cancel(self):
        if self.filtered(lambda doc: doc.state == "filed"):
            raise UserError(self.env._("Reopen a filed e-Payslip before cancelling it."))
        self.sudo().slip_ids.l10n_id_epayslip_id = False
        self.write({"state": "cancelled"})

    def action_reset(self):
        for doc in self.filtered(lambda doc: doc.state == "cancelled"):
            root = doc.company_id.root_id
            live = self.search([
                ("employee_id", "=", doc.employee_id.id), ("company_id", "child_of", root.id),
                ("date", "=", doc.date), ("state", "!=", "cancelled"),
            ])
            slips = self._l10n_id_slips(doc.employee_id.id, root.id, doc.date.replace(day=1), doc.date)
            if live or not slips:
                raise UserError(self.env._(
                    "%s cannot be restored: it has no confirmed payslip or already has a newer e-Payslip.",
                    doc.name))
            doc.state = "not_filed"
            doc.sudo()._l10n_id_rebuild(slips, doc.date)

    def _l10n_id_open(self):
        action = self.env["ir.actions.act_window"]._for_xml_id("l10n_id_coretax_dw.action_epayslip")
        action["context"] = {}
        if len(self) == 1:
            action.update(res_id=self.id, views=[(False, "form")])
        else:
            action["domain"] = [("id", "in", self.ids)]
        return action

    # ------------------------------------------------------------------ XML

    def action_export_xml(self):
        """BPMP or BPA1 XML of the selected e-Payslips that are not filed: one form and one NPWP at a time."""
        docs = self.filtered(lambda doc: doc.state == "not_filed" and doc.gross > 0)
        if not docs:
            raise UserError(self.env._("Select e-Payslips that are not filed and have income."))
        if len(set(docs.mapped("form"))) != 1:
            raise UserError(self.env._("Export BPMP and BPA1 separately."))
        handler = self.env["l10n_id.pph21.report.handler"]
        npwps = {digits(doc.company_id.vat or doc.company_id.root_id.vat) for doc in docs}
        npwp = sorted(npwps)[0]
        if len(npwps) != 1 or len(npwp) not in (15, 16):
            raise UserError(self.env._(
                "Set the company NPWP (Tax ID, 16 digits) first; select companies of one NPWP only."))

        problems, rows, seen = [], [], set()
        for doc in docs.sorted(lambda doc: (doc.company_id.name, doc.employee_id.name, doc.date)):
            key = (doc.employee_id.id, doc.date)
            if key in seen:
                problems.append(self.env._("More than one e-Payslip for the period: %s", doc.employee_id.name))
            seen.add(key)
            slip = doc.sudo().slip_ids.sorted(lambda slip: (slip.date_to, slip.id))[-1:]
            if not slip:
                problems.append(self.env._("%s: no confirmed payslip", doc.name))
                continue
            identity = handler._coretax_pph21_identity(slip, problems)
            if identity:
                rows.append(doc._l10n_id_bpa1_row(identity, npwp) if doc.form == "bpa1"
                            else doc._l10n_id_bpmp_row(identity, npwp))
        if problems:
            raise UserError(self.env._("Fix these employees first, then export again:\n%s", "\n".join(problems)))

        dates = docs.mapped("date")
        period = f"{max(dates):%Y-%m}" if min(dates) == max(dates) else f"{min(dates):%Y-%m}_{max(dates):%Y-%m}"
        if docs[0].form == "bpa1":
            return download_action(self.env, f"coretax_bpa1_{period}.xml", self._l10n_id_xml("A1Bulk", "A1", npwp, rows))
        return download_action(
            self.env, f"coretax_pph21_{period}.xml", self._l10n_id_xml("MmPayrollBulk", "MmPayroll", npwp, rows))

    def _l10n_id_bpmp_row(self, identity, npwp):
        return [
            ("TaxPeriodMonth", self.date.month), ("TaxPeriodYear", self.date.year),
            ("CounterpartOpt", identity["option"]),
            ("CounterpartPassport", identity["passport"] if identity["option"] == "Foreign" else ""),
            ("CounterpartTin", identity["tin"]), ("StatusTaxExemption", identity["status"]),
            ("Position", identity["position"]), ("TaxCertificate", self.tax_certificate),
            ("TaxObjectCode", self.tax_object), ("Gross", round(self.gross)), ("Rate", f"{self.rate:g}"),
            ("IDPlaceOfBusinessActivity", f"{npwp}000000"), ("WithholdingDate", self.date.isoformat()),
        ]

    def _l10n_id_bpa1_row(self, identity, npwp):
        """Values in the order of the DJP A1 schema; ``None`` is written as a nil element."""
        foreign = identity["option"] == "Foreign"
        return [
            ("WorkForSecondEmployer", "No"), ("TaxPeriodMonthStart", self.month_start),
            ("TaxPeriodMonthEnd", self.date.month), ("TaxPeriodYear", self.date.year),
            ("CounterpartOpt", identity["option"]),
            ("CounterpartPassport", identity["passport"] if foreign else None),
            ("CounterpartTin", identity["tin"]), ("TaxExemptOpt", identity["status"]),
            ("StatusOfWithholding", self.withholding_status), ("CounterpartPosition", identity["position"]),
            ("TaxObjectCode", self.tax_object), ("NumberOfMonths", 0),
            ("SalaryPensionJhtTht", round(self.salary)), ("GrossUpOpt", "No"),
            ("IncomeTaxBenefit", round(self.income_tax_benefit)), ("OtherBenefit", round(self.other_benefit)),
            ("Honorarium", round(self.honorarium)), ("InsurancePaidByEmployer", round(self.insurance)),
            ("Natura", round(self.natura)), ("TantiemBonusThr", round(self.bonus_thr)),
            ("PensionContributionJhtThtFee", round(self.pension)), ("Zakat", round(self.zakat)),
            ("PrevWhTaxSlip", None), ("TaxCertificate", self.tax_certificate),
            ("Article21IncomeTax", round(self.prior_tax)),
            ("IDPlaceOfBusinessActivity", f"{npwp.zfill(16)}000000"), ("WithholdingDate", self.date.isoformat()),
        ]

    @api.model
    def _l10n_id_xml(self, root, tag, npwp, rows):
        attributes = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        if root == "MmPayrollBulk":
            attributes = f'xsi:noNamespaceSchemaLocation="schema.xsd" {attributes}'
        xml = [
            '<?xml version="1.0" encoding="utf-8"?>', f"<{root} {attributes}>",
            f"  <TIN>{npwp}</TIN>", f"  <ListOf{tag}>",
        ]
        for row in rows:
            xml.append(f"    <{tag}>")
            xml += [
                f'      <{name} xsi:nil="true"/>' if value is None else f"      <{name}>{escape(value)}</{name}>"
                for name, value in row
            ]
            xml.append(f"    </{tag}>")
        xml += [f"  </ListOf{tag}>", f"</{root}>", ""]
        return "\n".join(xml)

    @api.depends("name", "employee_id", "date")
    def _compute_display_name(self):
        for doc in self:
            doc.display_name = f"{doc.name} ({doc.employee_id.name}, {format_date(self.env, doc.date, date_format='MMM y')})"


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    l10n_id_epayslip_id = fields.Many2one(
        "l10n_id.epayslip", "e-Payslip", readonly=True, copy=False, index="btree_not_null", ondelete="set null",
        groups="hr_payroll.group_hr_payroll_user")

    def write(self, vals):
        if vals.get("state") in ("draft", "cancel"):
            filed = self.sudo().l10n_id_epayslip_id.filtered(lambda doc: doc.state == "filed")
            if filed:
                raise UserError(self.env._(
                    "These payslips are on a filed e-Payslip (%s). Reopen it first.",
                    ", ".join(filed.mapped("name"))))
        result = super().write(vals)
        if "state" in vals:
            self.env["l10n_id.epayslip"]._l10n_id_sync(self)
        return result

    def action_l10n_id_generate_epayslip(self):
        """For payslips confirmed before this module, or after an e-Payslip was cancelled."""
        docs = self.env["l10n_id.epayslip"]._l10n_id_sync(self)
        if not docs:
            raise UserError(self.env._("Only confirmed payslips of Indonesian companies get an e-Payslip."))
        return docs._l10n_id_open()

    def action_l10n_id_open_epayslip(self):
        return self.l10n_id_epayslip_id._l10n_id_open()
