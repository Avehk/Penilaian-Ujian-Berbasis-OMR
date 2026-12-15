"""
Shared UI components for the OMR web app.

- Global CSS: hides Streamlit chrome (menu, toolbar, footer, sidebar collapse
  control) and gives the app a clean, web-like look.
- render_sidebar(): nicely styled left navigation (keeps the existing
  session-state based routing).
- render_header(): custom top header for the active page.
"""
from __future__ import annotations

import html
from typing import Optional, Sequence, Tuple

import streamlit as st

PageTuple = Tuple[str, str, str]

PAGES: Sequence[PageTuple] = (
    ("Dashboard", "dashboard", "🏠"),
    ("Template Builder", "templates", "📋"),
    ("Generator Lembar Jawaban", "answer_sheet", "📄"),
    ("Auto Grading / Scanner", "scanner", "📸"),
    ("Hasil & Laporan", "results", "📊"),
    ("Riwayat Pemrosesan", "history", "🕒"),
    ("Pengaturan & Tentang", "settings", "⚙️"),
)


GLOBAL_CSS = """
<style>
  /* --- Hide Streamlit chrome so the app looks like a normal website --- */
  header[data-testid="stHeader"],
  [data-testid="stToolbar"],
  [data-testid="stDeployButton"],
  [data-testid="stDecoration"],
  [data-testid="stStatusWidget"],
  [data-testid="stFooter"],
  section[data-testid="stSidebar"],
  [data-testid="stSidebarContent"],
  [data-testid="stSidebarCollapsedControl"],
  [data-testid="stSidebarCollapseButton"],
  [data-testid="stSidebarResizeHandle"],
  [aria-label="Sidebar"],
  [aria-label="Collapse sidebar"],
  [aria-label="Expand sidebar"],
  #stMenuButton,
  button[kind="header"],
  footer { display: none !important; }

  /* Main area must use the full width when there is no sidebar */
  [data-testid="stAppViewContainer"] { margin-left: 0 !important; }
  [data-testid="stMain"] { margin-left: 0 !important; }

  /* --- Global layout --- */
  .stApp { background: #f6f8fb; }
  .block-container { padding-top: 0.6rem !important; padding-bottom: 2.5rem;
                     max-width: 1240px; }
  h1, h2, h3 { letter-spacing: -0.02em; }
  div[data-testid="stAlert"] { border-radius: 12px; }
  div[data-testid="stMetric"] { background: #fff; border: 1px solid #e6eaf2;
                                border-radius: 12px; padding: 10px 12px; }
  .stButton > button { border-radius: 10px; font-weight: 600;
                       border: 1px solid #d7deea; }
  .stButton > button[kind="primary"] { border: none; }

  /* --- Sidebar --- */
  section[data-testid="stSidebar"] {
    background: #ffffff !important;
    border-right: 1px solid #e6eaf2 !important;
    box-shadow: 2px 0 14px rgba(16, 24, 40, 0.03);
  }
  section[data-testid="stSidebar"] .block-container { padding-top: 1.1rem !important; }
  .omr-side-brand { display: flex; align-items: center; gap: 11px; padding: 4px 4px 8px; }
  .omr-side-logo {
    width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center;
    font-size: 1.2rem; background: linear-gradient(135deg, #667eea, #764ba2);
    box-shadow: 0 4px 10px rgba(102, 126, 234, 0.28);
  }
  .omr-side-name { font-size: 1.02rem; font-weight: 800; color: #111827; line-height: 1.15; }
  .omr-side-sub { font-size: 0.76rem; color: #7c8798; margin-top: 2px; }
  .omr-side-label { font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
                    letter-spacing: 0.07em; color: #94a3b8; margin: 0 0 6px 4px; }

  section[data-testid="stSidebar"] .stButton > button {
    display: flex; align-items: center; justify-content: flex-start;
    width: 100%; min-height: 42px; padding: 8px 13px; margin: 3px 0;
    border-radius: 10px; border: 1px solid transparent; background: transparent;
    color: #526071; font-weight: 600; font-size: 0.93rem; text-align: left;
    box-shadow: none !important; transition: background 0.15s ease, color 0.15s ease;
  }
  section[data-testid="stSidebar"] .stButton > button p {
    margin: 0; text-align: left; width: 100%;
  }
  section[data-testid="stSidebar"] .stButton > button:hover {
    background: #f1f5f9; color: #1e293b; border-color: #e8edf5;
  }
  section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: #eef2ff; color: #3730a3; border-color: #e0e7ff; font-weight: 700;
  }
  section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
    background: #e6ebff;
  }

  /* Native Streamlit "Pages" dropdown, made neat */
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLinkContainer"] {
    margin: 3px 0;
  }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {
    position: relative; display: flex; align-items: center; min-height: 42px;
    padding: 8px 13px; border-radius: 10px; border: 1px solid transparent;
    text-decoration: none; color: #526071; font-weight: 600; font-size: 0.93rem;
    transition: background 0.15s ease, color 0.15s ease;
  }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover {
    background: #f1f5f9; color: #1e293b; border-color: #e8edf5;
  }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"],
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][data-active="true"],
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-selected="true"] {
    background: #eef2ff; color: #3730a3; border-color: #e0e7ff; font-weight: 700;
  }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"]::before {
    content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px;
    border-radius: 0 3px 3px 0; background: #667eea;
  }
  /* On the main app.py page Streamlit marks "app" active; show Dashboard instead. */
  section[data-testid="stSidebar"]:has([data-testid="stSidebarNavLink"][aria-current="page"] span[label="app"])
    [data-testid="stSidebarNavLink"]:has(span[label="dashboard"]) {
    background: #eef2ff; color: #3730a3; border-color: #e0e7ff; font-weight: 700;
  }
  section[data-testid="stSidebar"]:has([data-testid="stSidebarNavLink"][aria-current="page"] span[label="app"])
    [data-testid="stSidebarNavLink"]:has(span[label="dashboard"])::before {
    content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px;
    border-radius: 0 3px 3px 0; background: #667eea;
  }
  /* The entry for app.py duplicates Dashboard, so hide it. */
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="app"]) {
    display: none;
  }
  /* Friendly icons for the Pages links */
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="dashboard"]) p::before { content: "🏠  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="templates"]) p::before { content: "📋  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="answer sheet"]) p::before { content: "📄  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="scanner"]) p::before { content: "📸  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="results"]) p::before { content: "📊  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="history"]) p::before { content: "🕒  "; }
  section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:has(span[label="settings"]) p::before { content: "⚙️  "; }

  /* Collapse control: keep it, but make it look like a neat pill */
  section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button {
    border-radius: 9px !important; background: #f1f5f9 !important;
    border: 1px solid #e6eaf2 !important; color: #64748b !important;
  }
  section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button:hover {
    background: #e8edf5 !important; color: #3730a3 !important;
  }

  .omr-side-card {
    background: #f8fafc; border: 1px solid #e6eaf2; border-radius: 12px;
    padding: 11px 12px; margin-bottom: 4px;
  }
  .omr-badge { display: inline-block; padding: 2px 9px; border-radius: 999px;
               font-size: 0.72rem; font-weight: 700; background: #eef2ff; color: #3730a3; }
  .omr-side-title { font-weight: 700; color: #1f2937; font-size: 0.9rem; margin-top: 7px; }
  .omr-muted { color: #5b6475; font-size: 0.82rem; }

  /* --- Top header --- */
  .omr-topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
    flex-wrap: wrap; background: #ffffff; border: 1px solid #e6eaf2;
    border-radius: 16px; padding: 14px 20px 10px; margin-bottom: 1.15rem;
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
  }
  .omr-topbar-left { display: flex; align-items: center; gap: 13px; min-width: 0; }
  .omr-topbar-icon {
    width: 44px; height: 44px; border-radius: 13px; display: grid; place-items: center;
    font-size: 1.35rem; background: #eef2ff; flex-shrink: 0;
  }
  .omr-topbar-title { font-size: 1.32rem; font-weight: 800; color: #111827; line-height: 1.2; }
  .omr-topbar-sub { font-size: 0.8rem; color: #8792a4; margin-top: 2px; }
  .omr-topbar-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                      justify-content: flex-end; }
  .omr-chip { display: inline-block; padding: 5px 11px; border-radius: 999px;
              font-size: 0.78rem; font-weight: 600; background: #f1f5f9; color: #475569;
              border: 1px solid #e6eaf2; }
  .omr-chip-accent { background: #ecfdf5; color: #047857; border-color: #d1fae5; }

  /* --- Header navigation (replaces the Streamlit sidebar menu) --- */
  .omr-nav {
    display: flex; flex-wrap: nowrap; gap: 4px; width: 100%;
    margin-top: 4px; padding-top: 11px; padding-bottom: 2px;
    border-top: 1px solid #eef1f6;
    overflow-x: auto; overflow-y: hidden;
    -webkit-overflow-scrolling: touch; scrollbar-width: none;
  }
  .omr-nav::-webkit-scrollbar { display: none; }
  .omr-nav a {
    display: inline-flex; flex: 0 0 auto; align-items: center; gap: 5px;
    padding: 7px 9px; border-radius: 9px; border: 1px solid transparent;
    text-decoration: none; color: #64748b; font-size: 0.84rem;
    font-weight: 600; white-space: nowrap;
    transition: background 0.15s ease, color 0.15s ease;
  }
  .omr-nav a:hover { background: #f1f5f9; color: #1e293b; }
  .omr-nav a.omr-nav-active {
    background: #eef2ff; color: #3730a3; border-color: #e0e7ff; font-weight: 700;
  }

  /* Small cards */
  .omr-card { background: #fff; border: 1px solid #e6eaf2; border-radius: 14px;
              padding: 16px 18px; box-shadow: 0 1px 2px rgba(16,24,40,0.04); }

  @media (max-width: 900px) {
    .omr-topbar {
      flex-direction: column; align-items: stretch; gap: 8px;
      padding: 12px 14px 8px;
    }
    .omr-topbar-left { gap: 10px; }
    .omr-topbar-icon { width: 38px; height: 38px; font-size: 1.15rem; border-radius: 11px; }
    .omr-topbar-title { font-size: 1.12rem; }
    .omr-topbar-sub { font-size: 0.74rem; }
    .omr-topbar-right { justify-content: flex-start; }
    .block-container {
      padding-left: 0.8rem !important; padding-right: 0.8rem !important;
    }
  }

  @media (max-width: 600px) {
    .block-container {
      padding-top: 0.2rem !important; padding-bottom: 1.5rem !important;
      padding-left: 0.55rem !important; padding-right: 0.55rem !important;
    }
    .omr-topbar { border-radius: 12px; padding: 10px 11px 7px; margin-bottom: 0.8rem; }
    .omr-topbar-icon { width: 34px; height: 34px; border-radius: 10px; font-size: 1.05rem; }
    .omr-topbar-title { font-size: 1.02rem; }
    .omr-topbar-sub { font-size: 0.7rem; }
    .omr-chip { font-size: 0.7rem; padding: 4px 8px; }
    .omr-nav { gap: 4px; margin-top: 2px; padding-top: 8px; }
    .omr-nav a { padding: 6px 8px; font-size: 0.78rem; gap: 4px; }
    .omr-card { padding: 12px 13px; }
    div[data-testid="stMetric"] { padding: 8px 9px !important; }
    .stButton > button { padding: 6px 10px !important; font-size: 0.86rem !important; }
    h2 { font-size: 1.3rem !important; }
    h3 { font-size: 1.1rem !important; }
  }
</style>
"""


def apply_global_styles() -> None:
    """Inject the global stylesheet. Must be called before other UI elements."""
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)


def render_sidebar(
    info: Optional[Tuple[str, int, int]] = None,
    results_count: int = 0,
) -> None:
    """Render sidebar branding and template info. Navigation uses Streamlit Pages."""
    with st.sidebar:
        st.markdown(
            """
            <div class="omr-side-brand">
              <div class="omr-side-logo">📝</div>
              <div>
                <div class="omr-side-name">OMR System</div>
                <div class="omr-side-sub">Generator &amp; Auto Grading</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        if info:
            title, nq, no = info
            st.markdown(
                f"""
                <div class="omr-side-card">
                  <span class="omr-badge">Template aktif</span>
                  <div class="omr-side-title">{html.escape(str(title))}</div>
                  <div class="omr-muted">{int(nq)} soal · {int(no)} opsi</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.caption("Belum ada template aktif. Buka **Template Builder**.")

        st.caption("Gunakan menu **Pages** di sidebar untuk berpindah halaman.")
        st.divider()
        st.caption(f"Sesi ini: **{int(results_count)}** lembar diproses")


def render_header(
    active_key: str,
    info: Optional[Tuple[str, int, int]] = None,
) -> None:
    """Render a clean, web-like top header for the active page."""
    label = next((p[0] for p in PAGES if p[1] == active_key), "Dashboard")
    icon = next((p[2] for p in PAGES if p[1] == active_key), "🏠")

    if info:
        title, nq, no = info
        chip = (
            '<span class="omr-chip omr-chip-accent">'
            f"Template: {html.escape(str(title))} · {int(nq)} soal"
            "</span>"
        )
    else:
        chip = '<span class="omr-chip">Belum ada template aktif</span>'

    nav_items = []
    for nav_label, key, nav_icon in PAGES:
        cls = "omr-nav-active" if key == active_key else ""
        nav_items.append(
            f'<a class="{cls}" href="/{key}" target="_self">'
            f'{nav_icon} {html.escape(nav_label)}</a>'
        )
    nav_html = '<div class="omr-nav">' + "".join(nav_items) + "</div>"

    st.markdown(
        f"""
        <div class="omr-topbar">
          <div class="omr-topbar-left">
            <div class="omr-topbar-icon">{icon}</div>
            <div>
              <div class="omr-topbar-title">{html.escape(label)}</div>
              <div class="omr-topbar-sub">OMR Exam Generator &amp; Auto Grading System</div>
            </div>
          </div>
          <div class="omr-topbar-right">
            {chip}
          </div>
          {nav_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
