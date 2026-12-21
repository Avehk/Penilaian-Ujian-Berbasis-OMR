# Sistem Pembuat Lembar Ujian dan Penilaian OMR

Aplikasi web berbasis **Python + Streamlit** untuk:
1. **Membuat lembar jawaban ujian pilihan ganda** (PDF A4, siap cetak), dan
2. **Menilai otomatis** lembar jawaban yang sudah diisi menggunakan *Optical Mark Recognition* (OMR) dengan OpenCV.

Semua pemrosesan berjalan **lokal di server Python** — tidak ada API eksternal, cloud AI, atau database SQL/NoSQL.

---

## Fitur Utama

- **Pembuat Template**: buat/ubah template ujian (judul, jumlah soal, jumlah opsi A–E, kunci jawaban), validasi, impor/ekspor JSON.
- **Pembuat Lembar PDF**: lembar jawaban A4 dengan 4 marker registrasi sudut berkontras tinggi (30 pt), kotak tulis manual **Nama** dan **Kelas**, bulatan jawaban 3 kolom, dan koordinat layout yang konsisten dengan alur OMR. Lembar lama dengan marker 22 pt tetap didukung.
- **Pindai & Nilai**:
  - Unggah gambar (JPG/JPEG/PNG), pratinjau, dan proses beberapa file sekaligus.
  - Ambil foto dari kamera browser (`st.camera_input`).
  - **Live Scan**: kamera real-time via WebRTC; lembar dipindai otomatis saat 4 marker stabil, dengan tombol `Pindai Sekarang` sebagai cadangan. Hasil baru disimpan setelah dikonfirmasi.
  - **Penahan kemiringan**: foto agak miring tetap diproses dengan peringatan; foto terlalu miring dari samping ditahan dengan opsi ambil ulang atau paksa proses. Di Live Scan, pindai otomatis ditahan dan overlay meminta kamera dirapikan.
  - **Tab Tahap PCD** menampilkan urutan proses dalam bahasa Indonesia: `1.1 Gambar Asli`, `1.2 Grayscale (Keabuan)`, `1.3 Blur (Penghalusan)`, `1.4 Ambang Biner`, `1.5 Tepi (Canny)`, `2.1 Kontur`, `2.2 Kertas Terdeteksi`, `3.1 Hasil Koreksi Miring`, `4.1 Grid Bulatan`, `4.2 Anotasi`.
  - Opsi **Simpan gambar tiap tahap** menyimpan gambar proses ke `data/scans/tahap_<waktu>_<nama>/` dengan nama berurutan `tahap_01_gambar_asli.png` sampai `tahap_10_anotasi.png`.
- **Alur OMR (OpenCV/NumPy)**: proses gambar → deteksi kertas/marker → koreksi kemiringan → petakan bulatan → baca jawaban → nilai ujian → visualisasi/laporan.
- **Tinjau Jawaban Manual**: jawaban ganda/kosong/ragu ditandai, dapat dikoreksi manual, skor dihitung ulang (hasil otomatis asli tetap disimpan).
- **Laporan**: tabel hasil, detail per peserta, ekspor **CSV, JSON, PDF laporan** (individu & kelas), serta gambar lembar teranotasi.
- **Penyimpanan berbasis file**: template/hasil JSON lokal (dev). Di Streamlit Cloud bersifat **sementara** (session/ephemeral) — gunakan fitur unduh untuk menyimpan data.

---

## Struktur Proyek

```text
project/
├── app.py                         (titik masuk Streamlit)
├── requirements.txt
├── README.md
├── OMR_Development.ipynb          (opsional / pengembangan)
├── modules/
│   ├── __init__.py
│   ├── alur_utama.py              (pengatur urutan proses OMR)
│   ├── pengaturan.py              (konfigurasi & konstanta)
│   ├── tahap_01_proses_gambar.py  (muat, cek kualitas, grayscale, blur, ambang, tepi)
│   ├── tahap_02_deteksi_kertas.py (deteksi kertas & marker)
│   ├── tahap_03_koreksi_miring.py (koreksi perspektif)
│   ├── tahap_04_baca_jawaban.py   (deteksi isian bulatan)
│   ├── tahap_05_nilai_ujian.py    (penilaian)
│   ├── tahap_06_visualisasi.py    (gambar anotasi)
│   ├── tahap_07_buat_laporan.py   (laporan PDF)
│   ├── tahap_08_simpan_data.py    (penyimpanan lokal)
│   ├── buat_template.py           (pembuat template ujian)
│   ├── cetak_pdf.py               (pembuat lembar jawaban PDF)
│   ├── scan_kamera.py             (Live Scan: kamera real-time, gate marker, worker)
│   ├── navigasi.py                (kerangka & navigasi halaman)
│   └── tampilan.py                (helper tampilan)
├── tema/
│   ├── __init__.py
│   └── gaya.py                    (CSS/tema aplikasi)
├── pages/
│   ├── beranda.py
│   ├── template_ujian.py
│   ├── lembar_jawaban.py
│   ├── pemindai.py
│   ├── hasil_laporan.py
│   ├── riwayat.py
│   └── pengaturan.py
├── tests/
│   ├── test_pemindaian_langsung.py (gate marker, state machine, penahan kemiringan)
│   ├── test_sudut_perspektif.py    (akurasi alur pada lembar miring)
│   └── test_keselarasan_grid.py    (penyetelan lokal, tanpa koreksi afin global)
├── tools/
│   ├── evaluasi.py
│   ├── evaluasi_tekanan.py
│   ├── evaluasi_rotasi_360.py      (uji rotasi 0–360° + kemiringan & bayangan)
│   ├── uji_pembanding.py
│   ├── buat_lembar_terisi.py
│   └── buat_lembar_tekanan.py
└── data/
    ├── templates/
    ├── results/
    ├── scans/
    └── exports/
```

### Urutan Proses

| Tahap | Modul | Isi |
|---|---|---|
| 1 | `tahap_01_proses_gambar.py` | Muat gambar, cek kualitas, grayscale, blur, perbaikan cahaya, ambang biner, tepi Canny |
| 2 | `tahap_02_deteksi_kertas.py` | Deteksi kertas dan marker sudut |
| 3 | `tahap_03_koreksi_miring.py` | Koreksi perspektif |
| 4 | `tahap_04_baca_jawaban.py` | Pemetaan bulatan dan pembacaan isian |
| 5 | `tahap_05_nilai_ujian.py` | Penilaian dan koreksi manual |
| 6 | `tahap_06_visualisasi.py` | Gambar anotasi dan legenda |
| 7 | `tahap_07_buat_laporan.py` | Laporan PDF |
| 8 | `tahap_08_simpan_data.py` | Penyimpanan lokal dan gambar tahap |

---

## Persyaratan

- Python 3.9+ (disarankan 3.10/3.11)
- Dependensi ada di `requirements.txt`:
  - `streamlit`, `streamlit-webrtc`, `opencv-python-headless`, `numpy`, `Pillow`, `reportlab`, `pandas`, `matplotlib`
  - `streamlit-webrtc` dipakai Live Scan; `aiortc` dan `av` terpasang otomatis sebagai dependensinya. Unggah dan `st.camera_input` tetap berfungsi tanpa WebRTC.

---

## Cara Menjalankan (Lokal)

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

(`streamlit run app.py` juga berfungsi jika perintah `streamlit` ada di PATH.)
Setelah berjalan, buka URL yang ditampilkan Streamlit (biasanya `http://localhost:8501`). Karena `headless = true`, browser tidak dibuka otomatis — buka URL tersebut manual.

> Navigasi memakai **`st.navigation` / `st.Page` di sidebar** dengan ikon Material. Seluruh CSS ada di `tema/gaya.py`; `modules/tampilan.py` hanya helper tampilan. `modules/navigasi.py` dipakai bersama oleh `app.py` dan semua halaman. Status template aktif hanya tampil satu kali per halaman.

### Catatan Kamera
- Fitur kamera menggunakan input kamera browser. Browser akan meminta **izin akses kamera**.
- `st.camera_input` mengambil **satu foto jepretan**, bukan pindaian video berkelanjutan. Resolusi ditentukan browser, sehingga foto HD yang diunggah biasanya lebih akurat.
- Sebelum memproses, aplikasi menampilkan **pra-cek kualitas** (ketajaman, pencahayaan, resolusi) untuk unggah dan kamera, beserta saran dan tombol ambil ulang.
- **Live Scan** memakai WebRTC: pratinjau kamera berjalan terus, tetapi tiap lembar hanya diproses sekali setelah 4 marker stabil ±1 detik. Proses OMR berjalan di thread terpisah agar pratinjau tidak beku. Tekan **Simpan hasil** untuk memasukkannya ke daftar hasil.
- Kamera browser hanya bisa diakses dari konteks aman: `localhost` diperbolehkan, tetapi akses dari HP/IP LAN memerlukan **HTTPS** (mis. tunnel atau Streamlit Cloud). Streamlit Cloud kadang memerlukan **TURN server** agar WebRTC tersambung; mode Kamera tetap tersedia sebagai cadangan.

### Format Gambar yang Didukung
- Unggah: **JPG, JPEG, PNG**

---

## Cara Menggunakan (Alur Kerja)

1. **Beranda** → buat/impor template.
2. **Template Ujian** → isi judul, jumlah soal, opsi, dan **satu kunci jawaban per soal** → simpan/ekspor JSON.
3. **Lembar Jawaban** → buat PDF A4 → unduh → cetak.
4. Peserta menulis **Nama** dan **Kelas** pada kotak yang disediakan, lalu mengisi jawaban (1 pilihan per soal).
5. **Pindai & Nilai** → pilih template → **Unggah**, **Kamera**, atau **Live Scan** → proses → simpan hasil → tinjau jawaban tidak pasti bila ada.
6. **Hasil & Laporan** → lihat detail → ekspor CSV/JSON/PDF/gambar teranotasi.

---

## Penyimpanan & Privasi

- **Tidak ada database** (SQL/NoSQL). Data disimpan sebagai file (JSON/CSV/PDF/gambar) di folder `data/` saat lokal.
- Jika opsi **Simpan gambar tiap tahap** dicentang, gambar proses disimpan di `data/scans/tahap_<waktu>_<nama>/` dengan nama berurutan `tahap_01_gambar_asli.png` sampai `tahap_10_anotasi.png`.
- **Streamlit Community Cloud** memiliki filesystem **ephemeral**: file lokal dan riwayat dapat hilang setelah app restart/sesi berakhir. Aplikasi menggunakan session state untuk sesi aktif dan menyediakan tombol **unduh/ekspor** — *jangan mengandalkan riwayat permanen di cloud*.
- Gambar hasil pindai **tidak dikirim ke layanan eksternal** dan tidak memerlukan internet untuk pemrosesan OMR.

---

## Kalibrasi & Keterbatasan

Akurasi OMR sangat dipengaruhi kualitas cetak/foto (pencahayaan, fokus, sudut, resolusi, kerapatan isian). Jika hasil kurang akurat:
- Pastikan 4 marker sudut terlihat jelas. Marker cetak berbentuk kotak hitam berlubang; deteksi memakai lubang ini agar gumpalan bayangan tidak salah dikenali sebagai marker.
- Gunakan foto tegak lurus, terang, dan tajam (hindari blur/bayangan).
- Foto dari samping sedikit masih diproses; bila kemiringan melewati batas, aplikasi memberi peringatan dan menahan proses sampai foto diganti atau dipaksa.
- Isi bulatan penuh dan gelap; hapus bersih jika mengganti jawaban.
- Ambang isian ditentukan otomatis per soal; tidak ada ambang manual di halaman Pengaturan.

Jawaban **ganda / tidak pasti** tidak ditebak otomatis — akan ditandai untuk ditinjau manual.

---

## Referensi
Folder `Ref 1.pdf` dan `ref 2.pdf` disertakan di proyek sebagai bahan referensi (tidak dibaca otomatis oleh aplikasi).
