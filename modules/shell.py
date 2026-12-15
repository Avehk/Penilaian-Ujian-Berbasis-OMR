"""
Application shell shared by app.py and every page in pages/.

It applies the global styling, initializes session defaults, and renders the
sidebar/header. This makes Streamlit's built-in "Pages" dropdown usable: each
page file can call run_page(...) when Streamlit executes it directly.
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import Callable, Optional

import streamlit as st

from modules import ui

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
    """Navigate using Streamlit's native multipage router."""
    st.switch_page(f"pages/{page_key}.py")


def _template_info():
    tmpl = st.session_state.get("current_template")
    if not tmpl:
        return None
    if isinstance(tmpl, dict):
        return tmpl.get("title", "—"), tmpl.get("num_questions", 0), tmpl.get("num_options", 0)
    return getattr(tmpl, "title", "—"), getattr(tmpl, "num_questions", 0), getattr(tmpl, "num_options", 0)


def setup(active_key: str) -> None:
    """Prepare page config, styles, session defaults and chrome. Call first."""
    st.set_page_config(
        page_title="OMR Exam Generator & Auto Grading System",
        page_icon="📝",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    for d in ("data/templates", "data/results", "data/scans", "data/exports"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)

    for key, value in DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value
    st.session_state.pop("fill_threshold", None)

    ui.apply_global_styles()

    info = _template_info()
    ui.render_header(active_key, info)


def run_page(active_key: str, show_fn: Optional[Callable[[], None]] = None) -> None:
    """Set up the shell and render a page module's show() function."""
    setup(active_key)
    if show_fn is not None:
        show_fn()
        return
    try:
        mod = importlib.import_module(f"pages.{active_key}")
        mod.show()
    except Exception:
        st.error("Terjadi kesalahan saat memuat halaman.")
        with st.expander("Detail error (untuk debugging)"):
            import traceback
            st.code(traceback.format_exc())
