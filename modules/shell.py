"""
Shared shell for the Streamlit app.

app.py calls setup_app() once, then defines an st.navigation() sidebar and
runs the selected page. Each page file calls run_page(key, show) so it also
works when opened directly (AppTest / Streamlit page routing).
"""
from __future__ import annotations

import copy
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

_FLASH_KEY = "_shell_flash_queue"
_FLASH_ICONS = {
    "success": "✅",
    "info": "ℹ️",
    "warning": "⚠️",
    "error": "❌",
}


def go(page_key: str) -> None:
    st.switch_page(f"pages/{page_key}.py")


def flash(
    message: str,
    kind: str = "success",
    icon: Optional[str] = None,
    banner: bool = False,
) -> None:
    """Queue a toast (and optional inline banner) that survives st.rerun()."""
    queue = st.session_state.setdefault(_FLASH_KEY, [])
    queue.append({
        "message": message,
        "kind": kind,
        "icon": icon or _FLASH_ICONS.get(kind, "✅"),
        "banner": banner,
    })


def _render_flash() -> None:
    queue = st.session_state.pop(_FLASH_KEY, [])
    for item in queue:
        msg = item.get("message", "")
        kind = item.get("kind", "success")
        icon = item.get("icon", "✅")
        if msg:
            st.toast(msg, icon=icon)
            if item.get("banner"):
                fn = getattr(st, kind, st.info)
                fn(msg)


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
            st.session_state[key] = copy.deepcopy(value)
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
    _render_flash()
    if show_sidebar_status:
        ui.render_sidebar_status(_template_info())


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