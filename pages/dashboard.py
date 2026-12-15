"""
Dashboard page — main landing page of the OMR application.
"""
import streamlit as st
from modules.storage import StorageManager
from modules import shell


def show():
    st.write(
        "Buat lembar jawaban pilihan ganda (PDF A4) dan nilai otomatis hasil scan menggunakan OMR (OpenCV)."
    )

    # Status row
    tmpl = st.session_state.get("current_template")
    results = st.session_state.get("grading_results", [])
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Template aktif", "Ada" if tmpl else "Belum ada")
    s2.metric("Jumlah soal", (tmpl or {}).get("num_questions", 0) if isinstance(tmpl, dict) else 0)
    s3.metric("Diproses (sesi)", len(results))
    try:
        persisted = StorageManager().get_session_summary()["total_processed"]
    except Exception:
        persisted = 0
    s4.metric("Tersimpan (lokal)", persisted)

    st.divider()

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("#### 1) Template")
        st.caption("Atur judul, jumlah soal, opsi, dan kunci jawaban. Import/export JSON.")
        if st.button("Buka Template Builder", width="stretch", type="primary"):
            shell.go("templates")
    with c2:
        st.markdown("#### 2) Lembar Jawaban (PDF)")
        st.caption("Generate PDF A4 dengan marker registrasi, NIM 4 digit, dan bulatan jawaban.")
        if st.button("Generate Lembar Jawaban", width="stretch"):
            shell.go("answer_sheet")
    with c3:
        st.markdown("#### 3) Scan & Nilai")
        st.caption("Upload foto/scan, deteksi, koreksi perspektif, baca jawaban, dan grading.")
        if st.button("Mulai Auto Grading", width="stretch"):
            shell.go("scanner")

    st.divider()
    g1, g2 = st.columns([2, 1])
    with g1:
        st.markdown("#### Alur kerja")
        st.markdown(
            """
1. Buat/aktifkan **template** dan isi kunci jawaban (1 jawaban benar per soal).
2. **Generate PDF** lembar jawaban lalu cetak.
3. Peserta mengisi **NIM (4 digit)** dan bulatan jawaban (1 pilihan per soal).
4. **Upload/capture** lembar jawaban di halaman Scanner → proses OMR.
5. Tinjau jawaban *ganda/tidak pasti* (manual review) bila ada, lalu **ekspor** hasil/laporan.
"""
        )
    with g2:
        st.markdown("#### Status cepat")
        if tmpl:
            st.success(f"Template: **{tmpl.get('title','—')}**")
            if st.button("Lihat Hasil & Laporan", width="stretch"):
                shell.go("results")
        else:
            st.warning("Belum ada template aktif.")
            if st.button("Muat Template Default", width="stretch"):
                try:
                    from modules.template_builder import TemplateBuilder
                    b = TemplateBuilder()
                    t = b.get_default_template()
                    b.export_to_json(t)
                    st.session_state["current_template"] = {
                        "id": t.id, "title": t.title, "num_questions": t.num_questions,
                        "num_options": t.num_options, "option_labels": t.option_labels,
                        "answer_key": t.answer_key, "instructions": t.instructions,
                        "created_at": t.created_at, "schema_version": t.schema_version,
                    }
                    st.rerun()
                except Exception as e:
                    st.error(f"Gagal: {e}")

    st.caption("Catatan: di Streamlit Cloud penyimpanan bersifat sementara — ekspor data penting (JSON/CSV/PDF).")

if __name__ == "__main__":
    shell.run_page("dashboard", show)
