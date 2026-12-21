"""
Kerangka bersama aplikasi Streamlit.

app.py memanggil setup_app() sekali, lalu membuat navigasi sidebar st.navigation
dan menjalankan halaman terpilih. Tiap file halaman memanggil run_page(key, show)
supaya tetap bisa dibuka langsung (AppTest / routing halaman Streamlit).
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import Callable, Optional

import streamlit as st

from modules import tampilan

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "current_template": None,
    "grading_results": [],
    "last_scan_outputs": [],
    "processing_mode": "simple",
    "scoring_rules": {
        "correct": 1.0, "incorrect": 0.0,
        "blank": 0.0, "multiple": 0.0, "uncertain": 0.0,
    },
    "pending_corrections": {},
    "tmpl_num_q": 20,
    "tmpl_num_opt": 5,
    "tmpl_title": "",
    "tmpl_instr": "Gunakan pensil 2B. Isi bulatan sepenuhnya. Hapus bersih jika ingin mengubah jawaban.",
    "tmpl_answer_key": {},
}


def go(page_key: str) -> None:
    st.switch_page(f"pages/{page_key}.py")


def activate_template(obj) -> None:
    """Activate an ExamTemplate and keep builder form state in sync."""
    st.session_state["current_template"] = {
        "id": obj.id,
        "title": obj.title,
        "num_questions": obj.num_questions,
        "num_options": obj.num_options,
        "option_labels": list(obj.option_labels),
        "answer_key": dict(obj.answer_key),
        "instructions": obj.instructions,
        "created_at": obj.created_at,
        "schema_version": obj.schema_version,
    }
    st.session_state["tmpl_title"] = obj.title
    st.session_state["tmpl_num_q"] = obj.num_questions
    st.session_state["tmpl_num_opt"] = obj.num_options
    st.session_state["tmpl_instr"] = obj.instructions
    st.session_state["tmpl_answer_key"] = dict(obj.answer_key)
    st.session_state["tmpl_cfg"] = f"{obj.num_questions}|{obj.num_options}"


def _template_info():
    tmpl = st.session_state.get("current_template")
    if not tmpl:
        return None
    if isinstance(tmpl, dict):
        return tmpl.get("title", "—"), tmpl.get("num_questions", 0), tmpl.get("num_options", 0)
    return getattr(tmpl, "title", "—"), getattr(tmpl, "num_questions", 0), getattr(tmpl, "num_options", 0)


def _prepare() -> None:
    for d in ("data/templates", "data/results", "data/scans", "data/exports"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    for key, value in DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value
    st.session_state.pop("fill_threshold", None)
    tampilan.apply_global_styles()


def setup_app() -> None:
    """First Streamlit call in app.py: config + theme + session defaults."""
    st.set_page_config(
        page_title="Sistem Pembuat Lembar Ujian dan Penilaian OMR",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _prepare()
    tampilan.collapse_sidebar_on_mobile()


def setup_page(active_key: str, show_sidebar_status: bool = True) -> None:
    """Called by each page: theme, defaults and optional sidebar indicator."""
    _prepare()
    if show_sidebar_status:
        tampilan.render_sidebar_status(_template_info())


def run_page(
    active_key: str,
    show_fn: Optional[Callable[[], None]] = None,
    show_sidebar_status: bool = True,
) -> None:
    setup_page(active_key, show_sidebar_status)
    if show_fn is not None:
        show_fn()
        return
    try:
        mod = importlib.import_module(f"pages.{active_key}")
        mod.show()
    except Exception:
        st.error("Terjadi kesalahan saat memuat halaman.")
        with st.expander("Detail error"):
            import traceback
            st.code(traceback.format_exc())
