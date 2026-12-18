"""
Settings & About page.
"""
import streamlit as st
from modules import shell


def show():
    st.header("Pengaturan")
    tab_settings, tab_about = st.tabs(["Pengaturan", "Tentang Aplikasi"])
    with tab_settings:
        _settings_tab()
    with tab_about:
        _about_tab()


def _settings_tab():
    st.subheader("Pengaturan Pemrosesan OMR")
    st.caption("Pengaturan tersimpan di sesi aktif dan berlaku untuk pemrosesan berikutnya.")

    st.markdown("#### Deteksi Bulatan (Otomatis)")
    st.success(
        "Sistem mendeteksi isian bulatan **secara otomatis** (tanpa threshold manual) "
        "berdasarkan perbandingan densitas isian per soal/kolom NIM. "
        "Jawaban ganda/kosong/tidak pasti **tidak ditebak** dan akan ditandai untuk tinjauan manual."
    )

    st.markdown("#### Aturan Penilaian")
    col_a, col_b = st.columns(2)
    with col_a:
        score_correct = st.number_input(
            "Poin untuk Jawaban Benar",
            min_value=0.0, max_value=100.0,
            value=float(st.session_state.get("scoring_rules", {}).get("correct", 1.0)),
            step=0.5,
        )
        score_blank = st.number_input(
            "Poin untuk Tidak Menjawab",
            min_value=-10.0, max_value=10.0,
            value=float(st.session_state.get("scoring_rules", {}).get("blank", 0.0)),
            step=0.25,
        )
    with col_b:
        score_incorrect = st.number_input(
            "Poin untuk Jawaban Salah",
            min_value=-10.0, max_value=10.0,
            value=float(st.session_state.get("scoring_rules", {}).get("incorrect", 0.0)),
            step=0.25,
        )
        score_ambiguous = st.number_input(
            "Poin untuk Jawaban Ganda/Ragu",
            min_value=-10.0, max_value=10.0,
            value=float(st.session_state.get("scoring_rules", {}).get("multiple", 0.0)),
            step=0.25,
        )

    st.markdown("#### Mode Visualisasi Default")
    default_mode = st.radio(
        "Mode pemrosesan default",
        ["Sederhana", "Visualisasi Lengkap"],
        index=0 if st.session_state.get("processing_mode", "simple") == "simple" else 1,
        horizontal=True,
    )

    if st.button("Simpan Pengaturan", type="primary"):
        st.session_state["scoring_rules"] = {
            "correct": score_correct,
            "incorrect": score_incorrect,
            "blank": score_blank,
            "multiple": score_ambiguous,
            "uncertain": 0.0,
        }
        st.session_state["processing_mode"] = (
            "simple" if default_mode == "Sederhana" else "full_visualization"
        )
        st.success("Pengaturan disimpan untuk sesi ini.")

    st.divider()
    st.markdown("#### Kelola Data Sesi")
    st.warning("Penyimpanan di Streamlit Cloud bersifat sementara. Ekspor data penting sebelum keluar.")
    if st.button("Hapus Data Sesi", type="secondary"):
        st.session_state["confirm_clear_session"] = True
    if st.session_state.get("confirm_clear_session"):
        st.warning("Ini akan menghapus hasil penilaian dan template aktif dari sesi ini.")
        col_yes, col_no = st.columns(2)
        with col_yes:
            if st.button("Ya, Hapus Sesi", type="primary"):
                for k in ["grading_results", "current_template", "last_pdf_bytes", "last_pdf_name", "last_pdf_meta", "batch_pdf", "last_scan_outputs", "confirm_clear_session"]:
                    st.session_state.pop(k, None)
                try:
                    from modules.storage import StorageManager
                    store = StorageManager()
                    store.clear_active_template()
                    store.clear_session_data()
                except Exception:
                    pass
                shell.set_flash("Data sesi dihapus.", icon="🗑️")
                st.rerun()
        with col_no:
            if st.button("Batal"):
                st.session_state["confirm_clear_session"] = False
                st.rerun()


def _about_tab():
    st.subheader("OMR Exam Generator & Auto Grading System")
    st.markdown(
        """
Aplikasi web untuk **membuat lembar jawaban ujian pilihan ganda (PDF A4)** dan
**menilai otomatis** menggunakan *Optical Mark Recognition* (OMR) dengan OpenCV.

### Fitur
- Template Builder (judul, jumlah soal, opsi, 1 kunci/soal, import/export JSON)
- Generator PDF A4: 4 marker registrasi, NIM 7 digit (0–9, leading zero), 3 kolom jawaban
- Scanner/Upload/Kamera + batch processing
- Pipeline: preprocessing → deteksi marker/kertas → koreksi perspektif → mapping koordinat → baca NIM/jawaban → grading
- **Deteksi isian bulatan otomatis** (tanpa threshold manual); ganda/ragu tidak ditebak → manual review
- Ekspor: CSV, JSON, PDF laporan individu/kelas, gambar teranotasi

### Teknologi
Streamlit, OpenCV, NumPy, Pillow, ReportLab, Pandas, Matplotlib. Penyimpanan file lokal (tanpa database).

### Menjalankan lokal
```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

### Catatan privasi/penyimpanan
- Pemrosesan gambar dilakukan **lokal di server Python** (tidak dikirim ke layanan eksternal).
- Di **Streamlit Cloud**, file bersifat **sementara** — ekspor data penting (JSON/CSV/PDF).
"""
    )

if __name__ == "__main__":
    shell.run_page("settings", show)
