"""Dashboard: state-based entry point, one status source, one workflow."""
from __future__ import annotations

import streamlit as st

from modules import shell
from modules.storage import StorageManager

STEPS = ("Template", "Cetak", "Scan", "Review")


def _stepper(current: int) -> None:
    items = []
    for i, name in enumerate(STEPS, start=1):
        cls = "omr-step omr-step-current" if i == current else "omr-step"
        items.append(f'<div class="{cls}">{i}. {name}</div>')
    st.markdown('<div class="omr-stepper">' + "".join(items) + "</div>", unsafe_allow_html=True)


def _load_default() -> None:
    try:
        from modules.template_builder import TemplateBuilder

        builder = TemplateBuilder()
        tmpl = builder.get_default_template()
        builder.export_to_json(tmpl)
        shell.activate_template(tmpl)
        shell.set_flash(f"Template default '{tmpl.title}' telah diaktifkan.")
        st.rerun()
    except Exception as exc:
        st.error(f"Gagal memuat template: {exc}")


def _persisted_count() -> int:
    try:
        return int(StorageManager().get_session_summary()["total_processed"])
    except Exception:
        return 0


def show() -> None:
    tmpl = st.session_state.get("current_template")
    results = st.session_state.get("grading_results", [])

    if not tmpl:
        with st.container(border=True):
            st.header("Mulai dengan membuat template")
            st.write("Tentukan judul ujian, jumlah soal, opsi, dan kunci jawaban sebelum mencetak lembar jawaban.")
            st.markdown('<div class="omr-actions">', unsafe_allow_html=True)
            if st.button("Buka Template Builder", type="primary"):
                shell.go("templates")
            if st.button("Muat Template Default"):
                _load_default()
            st.markdown("</div>", unsafe_allow_html=True)
        _stepper(1)
        return

    title = tmpl.get("title", "—") if isinstance(tmpl, dict) else "—"
    nq = int(tmpl.get("num_questions", 0)) if isinstance(tmpl, dict) else 0
    has_pdf = bool(st.session_state.get("last_pdf_bytes"))
    outputs = st.session_state.get("last_scan_outputs", [])

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Template", title)
    m2.metric("Jumlah soal", nq)
    m3.metric("Diproses sesi ini", len(results))
    m4.metric("Tersimpan", _persisted_count())

    if results:
        step, key, action, hint = 4, "results", "Buka Hasil & Laporan", "Tinjau jawaban ganda/ragu dan ekspor laporan."
    elif outputs or has_pdf:
        step, key, action, hint = 3, "scanner", "Proses Scan", "Pindai lembar jawaban yang sudah dicetak."
    else:
        step, key, action, hint = 2, "answer_sheet", "Generate PDF", "Cetak lembar jawaban dari template ini."

    with st.container(border=True):
        st.header("Langkah berikutnya")
        st.write(hint)
        if st.button(action, type="primary"):
            shell.go(key)
    _stepper(step)


if __name__ == "__main__":
    shell.run_page("dashboard", show)
