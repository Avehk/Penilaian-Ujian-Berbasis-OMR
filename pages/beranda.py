"""Beranda: titik masuk berbasis status, satu sumber status, satu alur kerja."""
from __future__ import annotations

import streamlit as st

from modules import navigasi
from modules.tahap_08_simpan_data import StorageManager

STEPS = ("Template", "Cetak", "Pindai", "Tinjau")


def _stepper(current: int) -> None:
    items = []
    for i, name in enumerate(STEPS, start=1):
        cls = "omr-step omr-step-current" if i == current else "omr-step"
        items.append(f'<div class="{cls}">{i}. {name}</div>')
    st.markdown('<div class="omr-stepper">' + "".join(items) + "</div>", unsafe_allow_html=True)


def _load_default() -> None:
    try:
        from modules.buat_template import TemplateBuilder

        builder = TemplateBuilder()
        tmpl = builder.get_default_template()
        builder.export_to_json(tmpl)
        navigasi.activate_template(tmpl)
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
            if st.button("Buka Pembuat Template", type="primary"):
                navigasi.go("template_ujian")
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
        step, key, action, hint = 4, "hasil_laporan", "Buka Hasil & Laporan", "Tinjau jawaban ganda/ragu dan ekspor laporan."
    elif outputs or has_pdf:
        step, key, action, hint = 3, "pemindai", "Proses Pindai", "Pindai lembar jawaban yang sudah dicetak."
    else:
        step, key, action, hint = 2, "lembar_jawaban", "Buat PDF", "Cetak lembar jawaban dari template ini."

    with st.container(border=True):
        st.header("Langkah berikutnya")
        st.write(hint)
        if st.button(action, type="primary"):
            navigasi.go(key)
    _stepper(step)


if __name__ == "__main__":
    navigasi.run_page("beranda", show)
