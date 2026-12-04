"""Import of a Coretax "Daftar Bukti Potong" CSV export onto the e-Bukti: Coretax number and status."""

import csv
import io
from base64 import b64decode
from calendar import monthrange
from datetime import date

from odoo import fields, models
from odoo.exceptions import UserError

from .coretax_tools import digits

MONTHS = {
    "januari": 1, "februari": 2, "maret": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7, "agustus": 8,
    "september": 9, "oktober": 10, "november": 11, "desember": 12,
}
COLUMNS = {
    "masa": ("masa pajak", "taxperiodcode"),
    "slip": ("nomor pemotongan", "withholdingslipsnumber"),
    "status": ("status", "withholdingslipsstatus"),
    "tin": ("nomor identitas wp", "taxidentificationnumber"),
    "name": ("nama", "name"),
    "code": ("kode objek pajak", "taxobjectcode"),
    "base": ("dasar pengenaan pajak (rp)", "taxbase"),
    "tax": ("pajak penghasilan (rp)", "incometax"),
}
CANCELLED = ("batal", "cancel", "tidak valid")


def _number(value):
    value = "".join(char for char in (value or "") if char.isdigit() or char == ".")
    return float(value) if value.replace(".", "", 1).isdigit() else 0.0


def _period_end(masa):
    parts = masa.lower().split()
    if len(parts) != 2 or parts[0] not in MONTHS or not parts[1].isdigit():
        return None
    year, month = int(parts[1]), MONTHS[parts[0]]
    return date(year, month, monthrange(year, month)[1])


def _words(text):
    letters = "".join(char if char.isalpha() else " " for char in (text or "").lower())
    return {word for word in letters.split() if len(word) >= 4}


def _identity(partner):
    number = digits(partner.vat) or digits(partner.l10n_id_nik)
    return number.zfill(16) if len(number) in (15, 16) else number


def _find(items, index, base, tax, picked):
    """Up to 6 lines whose bases and taxes add up to the slip (to rounding)."""
    if picked and abs(base) <= 1.5 and abs(tax) <= 2.5:
        return picked
    if index >= len(items) or len(picked) >= 6 or base < -1.5:
        return None
    item = items[index]
    return _find(items, index + 1, base - item.base, tax - item.amount, [*picked, item]) or _find(
        items, index + 1, base, tax, picked)


class CoretaxImport(models.TransientModel):
    _name = "l10n_id.coretax.import"
    _description = "Coretax Import"

    file = fields.Binary("Coretax CSV")
    filename = fields.Char()
    result = fields.Text(readonly=True)

    def action_preview(self):
        self.ensure_one()
        self.result = self._run(apply=False)[0]
        return {
            "type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form",
            "views": [(False, "form")], "target": "new",
        }

    def action_import(self):
        self.ensure_one()
        report, unmatched = self._run(apply=True)
        self.result = report
        summary = report.split("\n", 1)[0]
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": self.env._("Coretax import"),
                "message": "\n".join([summary, *unmatched[:6]]),
                "type": "warning" if unmatched else "success",
                "sticky": bool(unmatched),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def _rows(self):
        if not self.file:
            raise UserError(self.env._("Choose the CSV exported from Coretax first."))
        text = b64decode(self.file).decode("utf-8-sig")
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) < 2:
            raise UserError(self.env._("The file has no data rows."))
        separator = ";" if lines[0].count(";") > lines[0].count(",") else ","
        table = []
        for cells in csv.reader(io.StringIO("\n".join(lines)), delimiter=separator):
            cells = [cell.strip() for cell in cells]
            while cells and not cells[0]:
                cells = cells[1:]
            table.append(cells)
        header = [cell.lower() for cell in table[0]]
        position = {}
        for key, names in COLUMNS.items():
            found = next((header.index(name) for name in names if name in header), None)
            if found is None:
                raise UserError(self.env._(
                    'Column "%s" not found. This is not a Coretax Daftar Bukti Potong export.', names[0]))
            position[key] = found
        width = max(position.values())
        rows = [{key: cells[at] for key, at in position.items()} for cells in table[1:] if len(cells) > width]
        # Oldest period first.
        return sorted(rows, key=lambda row: (_period_end(row["masa"]) or date.min, row["slip"]))

    def _run(self, apply):
        """Return ``(report text, unmatched lines)``; writes only when ``apply``."""
        documents = self.env["l10n_id.ebukti"].search(
            [("ebukti_type", "=", "bppu"), ("state", "!=", "cancelled"), ("base", ">", 0)], order="date, id")
        used = set()
        out = []
        counts = {"matched": 0, "known": 0, "reopened": 0, "unmatched": 0}
        for row in self._rows():
            slip = row["slip"]
            end = _period_end(row["masa"])
            if not end:
                out.append(f'? {slip}: cannot read the tax period "{row["masa"]}"')
                counts["unmatched"] += 1
                continue
            existing = documents.filtered(lambda doc, slip=slip: doc.coretax_number == slip)
            if any(word in row["status"].lower() for word in CANCELLED):
                if existing:
                    counts["reopened"] += 1
                    out.append(f"REOPEN {slip} ({row['status']}): {len(existing)} e-Bukti back to Not filed")
                    if apply:
                        existing.action_reopen()
                continue
            if existing:
                counts["known"] += 1
                out.append(f"already {slip}: {', '.join(existing.mapped('reference'))}")
                continue
            candidates = documents.filtered(
                lambda doc, end=end: doc.id not in used and doc.state == "not_filed" and doc.date <= end)
            solutions = self._match(row, candidates)
            if len(solutions) != 1:
                why = f"AMBIGUOUS ({', '.join(p.name for p, _docs in solutions)})" if solutions else "NO MATCH"
                out.append(f"{why} {slip}  {row['masa']}  {row['name']}  base {_number(row['base']):.0f}"
                           f"  tax {_number(row['tax']):.0f}")
                counts["unmatched"] += 1
                continue
            found = self.env["l10n_id.ebukti"].browse([doc.id for doc in solutions[0][1]])
            used.update(found.ids)
            counts["matched"] += 1
            payees = " + ".join(sorted({(doc.partner_id.name or "-")[:20] for doc in found}))
            bills = ", ".join(f"{doc.reference} ({doc.date})" for doc in found)
            out.append(f"OK {slip}  {row['name'][:28]}  <-  {payees}: {bills}")
            self._apply_slip(row, found, out, apply)
        head = (
            f"{'IMPORTED' if apply else 'PREVIEW (nothing saved)'}: {counts['matched']} matched, "
            f"{counts['known']} already known, {counts['reopened']} reopened, {counts['unmatched']} not matched"
        )
        unmatched = [line for line in out if line.startswith(("NO MATCH", "AMBIGUOUS", "?"))]
        return "\n".join([head, *out]), unmatched

    def _match(self, row, candidates):
        """``[(payee, lines)]`` whose open withholding lines add up to the slip."""
        base, tax = _number(row["base"]), _number(row["tax"])
        tin = digits(row["tin"])
        nik = digits(row["name"].split("#")[1]) if "#" in row["name"] else ""
        if not nik.strip("0"):
            nik = ""
        key = nik or (tin if not tin.startswith("999") else "")
        payees = candidates.partner_id
        if key:
            payees = payees.filtered(lambda p: _identity(p) in (key, key.zfill(16))) or payees

        def newest_first(lines):
            return sorted(lines, key=lambda line: (line.date, line.id), reverse=True)

        solutions = []
        for payee in payees:
            items = newest_first(candidates.filtered(lambda line, payee=payee: line.partner_id == payee))
            found = _find(items[:16], 0, base, tax, [])
            if found:
                solutions.append((payee, found))
        if not solutions and not key:
            # A slip without a TIN may pool several payees that have no NPWP/NIK in Odoo.
            pool = newest_first(candidates.filtered(lambda line: not _identity(line.partner_id)))
            found = _find(pool[:20], 0, base, tax, [])
            if found:
                solutions.append((found[0].partner_id, found))
        if len(solutions) > 1:
            words = _words(row["name"])
            named = [item for item in solutions if words & _words(item[0].name)]
            if len(named) == 1:
                return named
            fewest = min(len(item[1]) for item in solutions)
            solutions = [item for item in solutions if len(item[1]) == fewest]
        return solutions

    def _apply_slip(self, row, documents, out, apply):
        """Take over the filed object code, then mark the e-Bukti Filed."""
        code = self.env["l10n_id.coretax.object"].search([("code", "=", row["code"])], limit=1)
        for doc in documents:
            if code and doc.object_id != code:
                out.append(f"    code on {doc.reference}: {doc.object_id.code or 'none'} -> {code.code} (as filed)")
                if apply:
                    doc.object_id = code
        if apply:
            documents.write({"coretax_number": row["slip"], "state": "filed"})
