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

1. In Accounting settings, under Indonesian Taxes, set the PP 55 tax expense
   account and review the optional withholding, payable and vendor settings.
   When PPh 25 applies, enable it and choose the first year (it may be in the
   future). The PP 55 report stays available, but no PP 55 bill can be created
   for months from that year.
2. To use Bapenda reports, enable Pajak Bapenda and select a sales tax for
   each applicable activity. Include previous taxes when needed. For Hotel,
   also choose the invoice journal and fill in the NPWPD. The hotel report
   lists that journal's invoices; check-in and check-out dates come from a
   hotel module. For other activities the invoice journal is optional and for
   reference only. For Restaurant, check the Food Accounts and Beverage
   Accounts (picked from the revenue accounts, or created when missing). The
   restaurant reports show all revenue of type Income as food and beverage
   (other revenue accounts are shared between them by the day's sales) and
   apply the tax rate to the total; Other Income is left out.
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
generally, not just Indonesian reports. The Indonesian reports of this module
show whole rupiah, without decimals; ratios keep their decimals.

## License

LGPL-3 for the addon; see the manifest. Third-party reference material may
have separate terms.

## Frequently asked questions

**Does this work with Odoo Community?**
No. The addon depends on Odoo Enterprise modules, including Accounting,
Assets and Indonesian Payroll.

**Does it submit returns to Coretax?**
No. Upload the exported XML files to Coretax separately.

**Can I use my own chart of accounts?**
Yes, but review and adapt the supplied report formulas to your accounts before
relying on the results.

**Can I correct a filed record?**
An Accounting Manager can reopen an e-Bukti; a Payroll Manager can reopen an
e-Payslip. Review any amendment needed in Coretax separately.

## Support

Email: vasu@trvmglobal.com

---

# Indonesia - Coretax (Bahasa Indonesia)

Modul Odoo 19 untuk bukti potong, ekspor XML Coretax, pajak penggajian,
laporan akuntansi, dan laporan omzet pajak daerah.

## Persyaratan dan instalasi

- Odoo 19 dengan modul Enterprise, termasuk Accounting, Assets, Accounting
  Reports, Indonesian Payroll, dan Indonesian Coretax e-Faktur.
- Point of Sale dan lokalisasi Indonesia juga diperlukan.
- Cadangkan basis data dan uji instalasi pada salinannya. Tambahkan modul ini
  ke addons path, perbarui daftar Apps, lalu instal Indonesia - Coretax.
- Atur perusahaan sebagai perusahaan Indonesia dan isi nomor pajaknya.

## Konfigurasi

1. Di pengaturan Accounting, bagian Indonesian Taxes, atur akun beban pajak
   PP 55 dan tinjau pengaturan opsional untuk pemotongan, utang, dan vendor.
   Jika PPh 25 berlaku, aktifkan dan pilih tahun pertamanya (boleh tahun
   mendatang). Laporan PP 55 tetap tersedia, tetapi tagihan PP 55 tidak dapat
   dibuat untuk bulan sejak tahun tersebut.
2. Untuk laporan Bapenda, aktifkan Pajak Bapenda dan pilih pajak penjualan
   untuk setiap kegiatan yang berlaku. Sertakan pajak sebelumnya jika perlu.
   Untuk Perhotelan, pilih juga jurnal faktur dan isi NPWPD. Laporan hotel
   mendaftar faktur jurnal tersebut; tanggal check-in dan check-out berasal
   dari modul hotel. Untuk kegiatan lain, jurnal faktur bersifat opsional dan
   hanya sebagai referensi. Untuk Restoran, periksa Akun Makanan dan Akun Minuman
   (dipilih dari akun pendapatan, atau dibuat jika belum ada). Laporan
   restoran menampilkan semua pendapatan bertipe Pendapatan sebagai makanan
   dan minuman (akun pendapatan lain dibagi menurut penjualan hari itu), lalu
   mengenakan tarif pajak atas jumlahnya; Pendapatan Lain-lain tidak
   disertakan.
3. Pada pajak terkait, buka tab e-Bukti, aktifkan e-Bukti, dan pilih jenisnya.
   Atur kode objek default jika diperlukan. Baris tagihan menggunakan kode
   yang sudah ada, lalu kode produk, vendor, atau pajak.
4. Tinjau rumus laporan terhadap bagan akun Anda sebelum digunakan. Laporan
   tahunan bawaan dibuat untuk bagan akun enam digit tertentu.

## e-Bukti dan PPh Unifikasi

Posting tagihan dengan pajak pemotongan yang diaktifkan; e-Bukti akan dibuat
secara otomatis. Untuk tagihan lama, pilih tagihan dan gunakan Actions >
Generate e-Bukti. Buka Accounting > Indonesia > Withholding Tax > PPh Unifikasi,
pilih BPPU yang belum dilaporkan, lalu ekspor XML dan unggah ke Coretax secara
terpisah. Tinjau hasil Coretax, isi nomor Coretax, dan tandai sebagai filed,
atau gunakan Import Coretax CSV untuk mempratinjau dan mengimpor Daftar Bukti
Potong. Tinjau baris yang tidak cocok atau ambigu sebelum mengimpor. e-Bukti
yang sudah filed mengunci tagihannya; Accounting Manager dapat membukanya
kembali untuk koreksi.

## Penggajian

Slip gaji Indonesia yang dikonfirmasi menghasilkan e-Payslip. Untuk slip lama,
gunakan Actions > Generate e-Payslip. Buka Payroll > Payslips > e-Payslip,
tinjau data karyawan dan jumlahnya, lalu ekspor BPMP atau BPA1 secara terpisah.
Unggah XML ke Coretax, isi nomornya, lalu tandai sebagai filed. Payroll Manager
dapat membukanya kembali. Refresh mengganti nilai BPA1 yang dimasukkan manual.
Laporan PPh 21 / 25 juga menyediakan ekspor BPMP bulanan.

## Laporan dan aset

- Accounting > Indonesia > Income Tax > PP 55 menampilkan omzet dan pajak
  bulanan. Untuk bulan yang telah selesai, pilih perusahaan utama dan seluruh
  cabang, lalu gunakan Create PP 55 Bill untuk membuat atau membuka draf.
- Accounting > Indonesia > Regional Tax berisi laporan kegiatan Bapenda yang
  diaktifkan, termasuk pilihan sesuai pembukuan.
- Accounting > Indonesia > Coretax Annual Return berisi L1, L5, L11-B, dan
  ekspor penyusutan L9. Atur kelompok fiskal dan kode aset Coretax pada model
  aset atau aset sebelum mengekspor L9.
- L9 menggunakan penyusutan fiskal garis lurus dan menghitung bulan perolehan
  secara penuh. Aset yang dilepas selama tahun tersebut dihitung untuk setahun
  penuh; periksa hasilnya. Aset tidak berwujud tidak diekspor.

## Batasan penting

Hasil ekspor diunggah secara terpisah; modul ini tidak mengirimkan laporan
langsung ke Coretax. Tinjau perhitungan, pemetaan akun, berkas ekspor, dan
peraturan pajak terkini bersama tenaga pajak yang kompeten sebelum pelaporan.
Penyesuaian pembulatan XLSX berlaku untuk laporan akuntansi secara umum, tidak
hanya laporan Indonesia. Laporan Indonesia dari modul ini ditampilkan dalam
rupiah bulat, tanpa desimal; rasio tetap memakai desimal.

## Lisensi

LGPL-3 untuk modul ini; lihat manifest. Materi referensi pihak ketiga dapat
memiliki ketentuan tersendiri.

## Pertanyaan umum

**Apakah modul ini dapat digunakan dengan Odoo Community?**
Tidak. Modul ini bergantung pada modul Odoo Enterprise, termasuk Accounting,
Assets, dan Indonesian Payroll.

**Apakah modul ini mengirimkan laporan ke Coretax?**
Tidak. Unggah berkas XML hasil ekspor ke Coretax secara terpisah.

**Apakah saya dapat menggunakan bagan akun sendiri?**
Ya, tetapi tinjau dan sesuaikan rumus laporan bawaan dengan akun Anda sebelum
mengandalkan hasilnya.

**Apakah dokumen yang sudah dilaporkan dapat dikoreksi?**
Accounting Manager dapat membuka kembali e-Bukti; Payroll Manager dapat membuka
kembali e-Payslip. Tinjau pembetulan yang diperlukan di Coretax secara terpisah.

## Dukungan

Email: vasu@trvmglobal.com
