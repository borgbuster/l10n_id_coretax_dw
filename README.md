# Indonesia - Coretax

Odoo 19 addon for Indonesian withholding-tax records, Coretax XML exports,
payroll tax records, accounting reports and regional turnover reporting.

## Requirements and installation

- Odoo 19 with Enterprise modules, including Accounting, Assets, Accounting
  Reports, Indonesian Payroll and the Indonesian Coretax e-Faktur module.
- Point of Sale and the Indonesian localization are also required.
- Back up the database and test installation on a copy first. Put this addon
  on the addons path, update the Apps list and install Indonesia - Coretax.
- Configure the company as Indonesian and enter its tax identification number.

## Configure

1. In Accounting settings, under Indonesian Taxes, select the income tax
   regime. For PP 55, configure the tax expense account and review the
   optional withholding, payable and vendor settings.
2. To use Bapenda reports, enable Pajak Bapenda and select a sales tax for
   each applicable activity. Include previous taxes when needed.
3. On relevant taxes, open the e-Bukti tab, enable e-Bukti and select its type.
   Set a default object code where applicable. Bill lines use the existing
   line code, then the product, vendor or tax default.
4. Review the report formulas against your chart of accounts before use.
   The supplied annual reports were built for a specific six-digit chart.

## e-Bukti and PPh Unifikasi

Post a bill using an enabled withholding tax; its e-Bukti is generated
automatically. For older bills, select them and use Actions > Generate e-Bukti.
Open Accounting > Indonesia > Withholding Tax > PPh Unifikasi, select
unfiled BPPU records and export XML. Upload it to Coretax separately.
Review the Coretax result, enter the Coretax number and mark the record filed,
or use Import Coretax CSV to preview and import a Daftar Bukti Potong export.
Review unmatched and ambiguous rows before importing. A filed record locks its
bill; an Accounting Manager can reopen it when corrections are necessary.

## Payroll

Confirmed Indonesian payslips generate e-Payslips. For earlier payslips, use
Actions > Generate e-Payslip. Open Payroll > Payslips > e-Payslip, review the
employee information and amounts, and export BPMP or BPA1 separately. Upload
the XML to Coretax, enter its number and mark the record filed. A Payroll
Manager can reopen it. Refreshing replaces manually entered BPA1 values.
The PPh 21 / 25 report also provides a monthly BPMP export.

## Reports and assets

- Accounting > Indonesia > Income Tax > PP 55 shows monthly turnover and
  tax. For a completed month, select the main company and all branches,
  then use Create PP 55 Bill to create or open a draft bill.
- Accounting > Indonesia > Regional Tax contains the enabled Bapenda
  activity reports, including as-booked alternatives.
- Accounting > Indonesia > Coretax Annual Return contains L1, L5, L11-B
  and the L9 depreciation export. Set fiscal groups and Coretax asset codes
  on asset models or assets before exporting L9.
- L9 uses straight-line fiscal depreciation, counts the acquisition month in
  full, calculates assets disposed of during the year for the whole year,
  and excludes intangible assets. Check the result before filing.

## Important limitations

Exports are files for separate upload; this addon does not submit returns
directly to Coretax. Review calculations, account mappings, exported files
and current tax requirements with a qualified tax professional before filing.
The accounting-report XLSX rounding override applies to accounting reports
generally, not just Indonesian reports.

## License

LGPL-3 for the addon; see the manifest. Third-party reference material may
have separate terms.
