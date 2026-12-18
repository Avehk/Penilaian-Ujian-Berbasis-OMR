"""
Shared shell for the Streamlit app.

app.py calls setup_app() once, then defines an st.navigation() sidebar and
runs the selected page. Each page file calls run_page(key, show) so it also
works when opened directly (AppTest / Streamlit page routing).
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
    st.switch_page(f"pages/{page_key}.py")


def clear_pdf_state() -> None:
    """Drop cached PDF bytes so a sheet is regenerated after template changes."""
    for key in ("last_pdf_bytes", "last_pdf_name", "last_pdf_meta"):
        st.session_state.pop(key, None)


def set_flash(message: str, icon: str = "✅") -> None:
    """Queue a notification that survives st.rerun()."""
    st.session_state["_flash"] = {"message": str(message), "icon": icon}


def render_flash() -> None:
    """Show and clear the queued notification."""
    flash = st.session_state.pop("_flash", None)
    if not flash:
        return
    message = flash.get("message", "")
    if not message:
        return
    icon = flash.get("icon", "✅")
    st.toast(message, icon=icon)
    st.success(message, icon=icon)


def _apply_template_state(payload: dict) -> None:
    st.session_state["current_template"] = payload
    st.session_state["tmpl_title"] = payload.get("title", "")
    st.session_state["tmpl_num_q"] = payload.get("num_questions", 20)
    st.session_state["tmpl_num_opt"] = payload.get("num_options", 5)
    st.session_state["tmpl_instr"] = payload.get("instructions", "")
    st.session_state["tmpl_answer_key"] = dict(payload.get("answer_key") or {})
    st.session_state["tmpl_cfg"] = (
        f"{payload.get('num_questions', 20)}|{payload.get('num_options', 5)}"
    )


def activate_template(obj) -> None:
    """Activate an ExamTemplate, persist it, and keep builder state in sync."""
    payload = {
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
    _apply_template_state(payload)
    clear_pdf_state()
    try:
        from modules.storage import StorageManager

        StorageManager().save_active_template(payload)
    except Exception:
        pass


def clear_active_template() -> None:
    """Forget the active template both in session and on disk."""
    st.session_state["current_template"] = None
    clear_pdf_state()
    try:
        from modules.storage import StorageManager

        StorageManager().clear_active_template()
    except Exception:
        pass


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
    if not st.session_state.get("current_template"):
        try:
            from modules.storage import StorageManager

            saved = StorageManager().load_active_template()
            if saved:
                _apply_template_state(saved)
        except Exception:
            pass
    st.session_state.pop("fill_threshold", None)
    ui.apply_global_styles()


def setup_app() -> None:
    """First Streamlit call in app.py: config + theme + session defaults."""
    st.set_page_config(
        page_title="OMR Exam Generator & Auto Grading System",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _prepare()
    ui.collapse_sidebar_on_mobile()


def setup_page(active_key: str, show_sidebar_status: bool = True) -> None:
    """Called by each page: theme, defaults and optional sidebar indicator."""
    _prepare()
    if show_sidebar_status:
        ui.render_sidebar_status(_template_info())
    render_flash()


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
