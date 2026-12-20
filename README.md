# OMR Exam Generator & Auto Grading System

Aplikasi web berbasis **Python + Streamlit** untuk:
1. **Membuat lembar jawaban ujian pilihan ganda** (PDF A4, siap cetak), dan
2. **Menilai otomatis** lembar jawaban yang sudah diisi menggunakan *Optical Mark Recognition* (OMR) dengan OpenCV.

Semua pemrosesan berjalan **lokal di server Python** — tidak ada API eksternal, cloud AI, atau database SQL/NoSQL.

---

## Fitur Utama

- **Template Builder**: buat/ubah template ujian (judul, jumlah soal, jumlah opsi A–E, kunci jawaban), validasi, import/export JSON.
- **PDF Generator**: lembar jawaban A4 dengan 4 marker registrasi sudut berkontras tinggi (30 pt), kotak tulis manual **Nama** dan **Kelas**, bulatan jawaban 3 kolom, dan koordinat layout yang konsisten dengan engine OMR. Lembar lama dengan marker 22 pt tetap didukung.
- **Scanner / Auto Grading**:
  - Upload gambar (JPG/JPEG/PNG), preview, dan batch processing.
  - Capture dari kamera browser (`st.camera_input`).
  - **Live Scan**: kamera real-time via WebRTC; lembar dipindai otomatis saat 4 marker stabil, dengan tombol `Scan Sekarang` sebagai cadangan. Hasil baru disimpan setelah dikonfirmasi.
  - **Guard kemiringan**: foto agak miring tetap diproses dengan peringatan; foto terlalu miring dari samping ditahan dengan opsi ambil ulang atau paksa proses. Di Live Scan, auto-scan ditahan dan overlay meminta kamera dirapikan.
  - Mode **Sederhana** atau **Visualisasi Lengkap** (tahap OpenCV nyata).
- **OMR Engine (OpenCV/NumPy)**: load → preprocessing → deteksi kertas/marker → koreksi perspektif → pemetaan koordinat bulatan → deteksi isian → baca jawaban → grading.
- **Confidence & Manual Review**: jawaban ganda/kosong/tidak pasti ditandai, dapat dikoreksi manual, skor dihitung ulang (hasil otomatis asli tetap disimpan).
- **Laporan**: tabel hasil, detail per peserta, ekspor **CSV, JSON, PDF laporan** (individu & batch/kelas), serta gambar lembar teranotasi.
- **Penyimpanan file-based**: template/hasil JSON lokal (dev). Di Streamlit Cloud bersifat **sementara** (session/ephemeral) — gunakan fitur download untuk menyimpan data.

---

## Struktur Proyek

```text
project/
├── app.py
├── requirements.txt
├── README.md
├── OMR_Development.ipynb        (opsional / pengembangan)
├── modules/
│   ├── __init__.py
│   ├── config.py
│   ├── template_builder.py
│   ├── pdf_generator.py
│   ├── image_preprocessing.py
│   ├── paper_detection.py
│   ├── perspective_correction.py
│   ├── bubble_detection.py
│   ├── grading.py
│   ├── visualization.py
│   ├── report_generator.py
│   ├── storage.py
│   ├── pipeline.py
│   └── live_scan.py             (kamera real-time + marker gate + worker thread)
├── pages/
│   ├── dashboard.py          (juga bisa dibuka lewat dropdown "Pages")
│   ├── templates.py
│   ├── answer_sheet.py
│   ├── scanner.py
│   ├── results.py
│   ├── history.py
│   └── settings.py
├── tests/
│   ├── test_live_scan.py        (gate marker, state machine, guard kemiringan)
│   ├── test_perspective_angles.py (akurasi pipeline pada lembar miring)
│   └── test_grid_alignment.py   (refinement lokal, tanpa koreksi afin global)
├── tools/
│   └── evaluate_rotation_360.py (uji rotasi 0–360° + kemiringan & bayangan)
└── data/
    ├── templates/
    ├── results/
    ├── scans/
    └── exports/
```

---

## Persyaratan

- Python 3.9+ (disarankan 3.10/3.11)
- Dependensi ada di `requirements.txt`:
  - `streamlit`, `streamlit-webrtc`, `opencv-python-headless`, `numpy`, `Pillow`, `reportlab`, `pandas`, `matplotlib`
  - `streamlit-webrtc` dipakai Live Scan; `aiortc` dan `av` terpasang otomatis sebagai dependensinya. Upload dan `st.camera_input` tetap berfungsi tanpa WebRTC.

---

## Cara Menjalankan (Lokal)

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

(`streamlit run app.py` juga berfungsi jika perintah `streamlit` ada di PATH.)
Setelah berjalan, buka URL yang ditampilkan Streamlit (biasanya `http://localhost:8501`). Karena `headless = true`, browser tidak dibuka otomatis — buka URL tersebut manual.

> Navigasi memakai **`st.navigation` / `st.Page` di sidebar** dengan ikon Material (tanpa emoji). Seluruh CSS ada di `ui/theme.py`; `modules/ui.py` hanya helper tampilan. `modules/shell.py` dipakai bersama oleh `app.py` dan semua halaman. Status template aktif hanya tampil satu kali per halaman.

### Catatan Kamera
- Fitur kamera menggunakan input kamera browser. Browser akan meminta **izin akses kamera**.
- `st.camera_input` mengambil **satu foto jepretan**, bukan scan video berkelanjutan. Resolusi ditentukan browser, sehingga foto HD yang di-upload biasanya lebih akurat.
- Sebelum memproses, aplikasi menampilkan **pra-cek kualitas** (ketajaman, pencahayaan, resolusi) untuk upload dan kamera, beserta saran dan tombol ambil ulang.
- **Live Scan** memakai WebRTC: preview kamera berjalan terus, tetapi tiap lembar hanya diproses sekali setelah 4 marker stabil ±1 detik. Proses OMR berjalan di thread terpisah agar preview tidak beku. Tekan **Simpan hasil** untuk memasukkannya ke daftar hasil.
- Kamera browser hanya bisa diakses dari konteks aman: `localhost` diperbolehkan, tetapi akses dari HP/IP LAN memerlukan **HTTPS** (mis. tunnel atau Streamlit Cloud). Streamlit Cloud kadang memerlukan **TURN server** agar WebRTC tersambung; mode Kamera tetap tersedia sebagai cadangan.

### Format Gambar yang Didukung
- Upload: **JPG, JPEG, PNG**

---

## Cara Menggunakan (Alur Kerja)

1. **Dashboard** → buat/import template.
2. **Template Builder** → isi judul, jumlah soal, opsi, dan **satu kunci jawaban per soal** → simpan/export JSON.
3. **Generator Lembar Jawaban** → download PDF A4 → cetak.
4. Peserta menulis **Nama** dan **Kelas** pada kotak yang disediakan, lalu mengisi jawaban (1 pilihan per soal).
5. **Auto Grading / Scanner** → pilih template → **Unggah**, **Kamera**, atau **Live Scan** → proses → simpan hasil → tinjau jawaban tidak pasti bila ada.
6. **Hasil & Laporan** → lihat detail → ekspor CSV/JSON/PDF/gambar teranotasi.

---

## Penyimpanan & Privasi

- **Tidak ada database** (SQL/NoSQL). Data disimpan sebagai file (JSON/CSV/PDF/gambar) di folder `data/` saat lokal.
- **Streamlit Community Cloud** memiliki filesystem **ephemeral**: file lokal dan riwayat dapat hilang setelah app restart/sesi berakhir. Aplikasi menggunakan session state untuk sesi aktif dan menyediakan tombol **download/ekspor** — *jangan mengandalkan riwayat permanen di cloud*.
- Gambar hasil scan **tidak dikirim ke layanan eksternal** dan tidak memerlukan internet untuk pemrosesan OMR.

---

## Kalibrasi & Keterbatasan

Akurasi OMR sangat dipengaruhi kualitas cetak/foto (pencahayaan, fokus, sudut, resolusi, kerapatan isian). Jika hasil kurang akurat:
- Pastikan 4 marker sudut terlihat jelas. Marker cetak berbentuk kotak hitam berlubang; deteksi memakai lubang ini agar gumpalan bayangan tidak salah dikenali sebagai marker.
- Gunakan foto tegak lurus, terang, dan tajam (hindari blur/bayangan).
- Foto dari samping sedikit masih diproses; bila kemiringan melewati batas, aplikasi memberi peringatan dan menahan proses sampai foto diganti atau dipaksa.
- Isi bulatan penuh dan gelap; hapus bersih jika mengganti jawaban.
- Ambang isian ditentukan otomatis per soal; tidak ada threshold manual di halaman Pengaturan.

Jawaban **ganda / tidak pasti** tidak ditebak otomatis — akan ditandai untuk ditinjau manual.

---

## Referensi
Folder `Ref 1.pdf` dan `ref 2.pdf` disertakan di proyek sebagai bahan referensi (tidak dibaca otomatis oleh aplikasi). 
