"""
Presentation helpers. All styling lives in ui/theme.py; this module only
injects it and renders the single shared template-status line.
"""
from __future__ import annotations

import html
from typing import Optional, Tuple

import streamlit as st

from ui import theme


def apply_global_styles() -> None:
    theme.apply_theme()


def collapse_sidebar_on_mobile() -> None:
    """Close the navigation drawer on small screens using the native control."""
    st.iframe(
        """
        <script>
          setTimeout(function () {
            try {
              if (window.parent.innerWidth <= 640) {
                var btn = window.parent.document.querySelector(
                  '[aria-label="Collapse sidebar"]'
                );
                if (btn) btn.click();
              }
            } catch (e) {}
          }, 250);
        </script>
        """,
        width="content",
        height=1,
    )


def render_grading_context(
    info: Optional[Tuple[str, int, int]],
    answer_key: Optional[dict],
    option_labels: Optional[list] = None,
    switcher=None,
) -> None:
    """Panel showing exactly which template and answer key grading uses."""
    if not info:
        return
    title, nq, no = info
    safe = str(title).replace("<", "&lt;").replace(">", "&gt;")
    labels = option_labels or ["A", "B", "C", "D", "E"]
    cells = []
    for q in range(1, int(nq) + 1):
        answer = (answer_key or {}).get(str(q), "—")
        cells.append(
            f'<span class="omr-key-cell"><b>{q}</b> '
            f'{html.escape(str(answer))}</span>'
        )
    with st.container(border=True):
        if switcher is not None:
            switcher()
        notice = st.session_state.pop("template_switch_notice", None)
        if notice:
            st.warning(notice)
        st.markdown(f"**Template penilaian:** {safe}")
        st.caption(f"{int(nq)} soal · opsi {', '.join(str(x) for x in labels)} · {int(no)} opsi")
        with st.expander("Kunci jawaban", expanded=False):
            st.caption("Kunci ini yang dipakai untuk grading.")
            st.markdown(
                '<div class="omr-key-grid">' + "".join(cells) + "</div>",
                unsafe_allow_html=True,
            )


def render_sidebar_status(info: Optional[Tuple[str, int, int]] = None) -> None:
    """Single active-template indicator, pinned at the bottom of the sidebar."""
    if info:
        title, nq, _ = info
        safe = str(title).replace("<", "&lt;").replace(">", "&gt;")
        body = (
            f'<span class="omr-side-active-label">'
            f'<span class="omr-dot omr-dot-green"></span>Template aktif</span>'
            f'<br><strong>{safe}</strong><br>{int(nq)} soal'
        )
        css_class = "omr-side-template omr-side-active"
    else:
        body = "Belum ada template aktif"
        css_class = "omr-side-template"
    with st.sidebar:
        st.markdown(f'<div class="{css_class}">{body}</div>', unsafe_allow_html=True)
