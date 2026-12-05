# l10n_id_coretax_dw: to-do list

## Next step: e-Payslips

- [ ] Generate e-Payslips for the existing payslips.
- [ ] Fill missing employee NIKs first.
- [ ] Confirm the open choices: one e-Payslip per employee NPWP and month; service charge in BPA1 `OtherBenefit`;
      BPA1 prior tax includes DTP months.

## Module changes

- [x] No Filed without a Coretax ID (19.0.11.0).
- [x] L9 export: Tax Year is a year selector (19.0.11.0).
- [x] PPh 25 with a first year, next to PP 55 settings that are always active (19.0.11.0). The income tax regime
      choice is gone. Earlier years work as before; from the PPh 25 year no PP 55 bill can be created.
- [ ] PP 55 report: show the payment date for tax booked on ordinary vendor bills (now "Booked without a bill").

## Pajak Bapenda reports

- [x] Parking and entertainment keep the daily reports from the sales tax.
- [x] Restaurant (19.0.13.0): daily food and beverage revenue from the accounts of type Income (other revenue shared
      between them by the day's sales; the tax office takes no further column), tax at the PB1
      rate on the total. The owner decided on Profit and Loss revenue only: service charge booked outside it is not
      in the base.
- [ ] Get the tax office's view in writing on service charge in the restaurant tax base.
- [x] Hotel: monthly report from the chosen invoice journal, one row per booked room (per invoice without stay data). Method confirmed by the owner with the local
      tax office: invoice figures before taxes, then credit notes off (commission shared equally); tax is the rate on
      the net. Credit notes are shown on screen only, not in exports.
- [ ] Get the tax office's method in writing (UU 1/2022 Pasal 57 speaks of the amount paid by the consumer).

## Switching from PP 55 to PPh 25

### Rules (confirm against the regulation text before relying on them)

- Turnover above 4.8 billion during a year: PP 55 still applies to the end of that tax year, general rules from the
  next ([DDTC, 14 Jan 2026](https://news.ddtc.co.id/berita/nasional/1816596/omzet-tembus-rp48-miliar-tak-ada-angsuran-pph-25-di-tahun-pertama)).
- PPh 25 instalments are nil in the first year after leaving PP 55 (Kring Pajak, same article). Probable basis is the
  new-taxpayer rule of PMK 81/2024 Pasal 226-237; no source read so far says so.
- A PT keeps PP 55 for at most 3 tax years, and PP 20/2026 closes it to new PTs
  ([DDTC](https://news.ddtc.co.id/berita/nasional/1824026/mulai-2027-sejumlah-wp-badan-tak-bisa-lagi-pakai-pph-final-umkm)).
- Annual tax uses the Pasal 17 rate with the Pasal 31E reduction (turnover up to 50 billion: half rate on the taxable
  income that corresponds to the first 4.8 billion).

### Steps

1. Close the last PP 55 year: every month booked and paid, including December.
2. In Accounting settings enable PPh 25 and choose the first year (it may be set ahead).
3. From 1 January of the new year: no more PP 55 bills; customers withhold PPh 23 (a credit) instead of the 0.5%.
4. Check the accounts for PPh 25 prepaid (142304), PPh 25 payable (219104), PPh 29 payable (219105), overpayment
   (165101) and PPh 23 withheld by customers.
5. Reserve cash during the first year: with nil instalments the whole year's tax falls due as PPh 29.
6. After the first general-regime return, compute the PPh 25 instalment and start monthly bills.

### Reports

| Report | After the switch |
|---|---|
| PP 55 (0.5% Final) | Keep for past years only; no bills for new months |
| Coretax L5 | Keep turnover. Section B (final tax) keep for the last PP 55 return, hide for later years |
| PPh 21 / 25 | Keep. The PPh 25/29 section becomes active; the PP 55 memo line stays for history |
| Coretax L1 | Keep; becomes the base for fiscal corrections |
| Coretax L9 | Keep; fiscal depreciation now changes the tax due |
| Coretax L11-B | Keep; debt to equity now limits deductible interest |
| e-Bukti, PPh Unifikasi, e-Payslip | No change |
| Pajak Bapenda | No change |

### To build for the general regime

- [ ] Fiscal reconciliation (commercial profit to taxable income).
- [ ] PPh Badan computation with Pasal 31E and tax credits (PPh 22/23/25).
- [ ] PPh 25 instalment calculation and monthly bill.
- [ ] Report of PPh 23 withheld by customers, matched to their slips.
