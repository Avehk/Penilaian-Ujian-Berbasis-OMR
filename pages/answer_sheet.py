"""
Answer Sheet Generator page — generate and download printable A4 PDF answer sheets.
"""
import streamlit as st
from modules.template_builder import TemplateBuilder
from modules.pdf_generator import PDFGenerator
from modules import shell


def show():
    st.header("Lembar Jawaban")
    st.caption("Hasil PDF A4 siap cetak berdasarkan template aktif.")

    tmpl_dict = st.session_state.get("current_template")
    if not tmpl_dict:
        st.warning("Belum ada template aktif. Buat atau aktifkan template terlebih dahulu.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Ke Template Builder", type="primary", width="stretch"):
                shell.go("templates")
        with c2:
            if st.button("Muat Template Default", width="stretch"):
                _load_default()
        return

    try:
        tmpl = TemplateBuilder().import_from_dict(tmpl_dict)
    except Exception as e:
        st.error(f"Template tidak valid: {e}")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Judul", tmpl.title)
    c2.metric("Soal", tmpl.num_questions)
    c3.metric("Opsi", f"{tmpl.num_options} ({', '.join(tmpl.option_labels)})")
    c4.metric("Kunci terisi", f"{len(tmpl.answer_key)}/{tmpl.num_questions}")

    with st.expander("Lihat kunci jawaban"):
        cols = st.columns(5)
        for i, (q, a) in enumerate(sorted(tmpl.answer_key.items(), key=lambda x: int(x[0]))):
            cols[i % 5].write(f"**{q}.** {a}")

    st.divider()
    st.subheader("Preview spesifikasi")
    st.markdown(
        f"""
- **Kertas**: A4 Portrait (210 × 297 mm)
- **Marker registrasi**: 4 penanda di sudut untuk deteksi & koreksi perspektif
- **Data peserta**: kotak tulis manual untuk **Nama** dan **Kelas** (tidak dibaca mesin)
- **Soal**: {tmpl.num_questions} soal, {tmpl.num_options} opsi ({', '.join(tmpl.option_labels)}), 3 kolom
- **Bulatan**: ukuran ~5 mm, jarak diperlebar agar mudah diisi & terbaca
"""
    )

    st.divider()
    st.subheader("Generate PDF")
    st.info(
        "Tips cetak: gunakan skala **100% / Actual size** (hindari *Fit to page* jika memotong marker). "
        "Pastikan hasil cetak tajam dan marker sudut terlihat jelas."
    )

    if st.button("Generate PDF", type="primary", width="stretch"):
        with st.spinner("Membuat PDF..."):
            try:
                pdf_bytes, layout = PDFGenerator().generate_answer_sheet(tmpl)
                st.session_state["last_pdf_bytes"] = pdf_bytes
                st.session_state["last_pdf_name"] = _safe_name(tmpl.title)
                st.session_state["last_pdf_meta"] = {
                    "title": tmpl.title,
                    "questions": tmpl.num_questions,
                    "mapped": len(layout.question_bubble_coords),
                }
                st.success(
                    f"PDF berhasil dibuat ({tmpl.num_questions} soal, {len(layout.question_bubble_coords)} terpetakan)."
                )
            except Exception as e:
                st.error(f"Gagal generate PDF: {e}")
                with st.expander("Detail error"):
                    import traceback
                    st.code(traceback.format_exc())

    pdf_bytes = st.session_state.get("last_pdf_bytes")
    if pdf_bytes:
        name = st.session_state.get("last_pdf_name", "lembar_jawaban")
        meta = st.session_state.get("last_pdf_meta", {})
        st.download_button(
            "Download PDF Lembar Jawaban",
            data=pdf_bytes,
            file_name=f"lembar_jawaban_{name}.pdf",
            mime="application/pdf",
            type="primary",
            width="stretch",
        )
        st.caption(f"Untuk: **{meta.get('title', tmpl.title)}** · {meta.get('questions', tmpl.num_questions)} soal")

    with st.expander("Instruksi pengisian untuk peserta"):
        st.markdown(
            """
1. Gunakan **pensil 2B**. Isi bulatan **penuh & gelap** (bukan centang/silang).
2. Satu soal = **satu jawaban**. Jika ragu/ganda, hasil akan ditandai untuk ditinjau.
3. Untuk mengganti jawaban, **hapus bersih** sampai tidak ada bekas.
4. Isi kotak **Nama** dan **Kelas** dengan tulisan yang jelas; keduanya tidak dinilai otomatis.
5. Jangan melipat, mencoret area marker sudut, atau menutup bulatan.
"""
        )


def _safe_name(s: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in (s or "template"))[:40]


def _load_default():
    try:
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

if __name__ == "__main__":
    shell.run_page("answer_sheet", show)
