"""
Single source of truth for the OMR app's visual theme.

Academic/technical look: light gray canvas, white bordered panels,
dark primary blue, restrained status colors, generous spacing.
Typography is deliberately enlarged: 18px root, 17px body, 15px captions.
"""
from __future__ import annotations

import streamlit as st

CSS = """
<style>
  html { font-size: 18px !important; }
  :root {
    --bg: #F7F8FA;
    --panel: #FFFFFF;
    --ink: #111827;
    --ink-2: #4B5563;
    --line: #E3E6EB;
    --blue: #1E40AF;
    --blue-hover: #1E3A8A;
    --blue-active: #172554;
    --nav-active-bg: #EEF2FF;
    --nav-hover-bg: #F3F4F6;
    --green: #15803D;
    --orange: #B45309;
    --red: #B91C1C;
    --sans: "Inter", "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, Menlo, Consolas, monospace;
  }

  /* Canvas */
  .stApp { background: var(--bg) !important; color: var(--ink) !important;
           font-family: var(--sans) !important; font-size: 18px !important; }
  [data-testid="stHeaderActionElements"], [data-testid="stDeployButton"],
  [data-testid="stDecoration"] { display: none !important; }
  .block-container { padding: 24px 32px 40px !important; max-width: 1200px !important; }

  /* Sidebar: 320px, larger navigation */
  section[data-testid="stSidebar"], [data-testid="stSidebar"] {
    width: 320px !important; min-width: 320px !important;
    background: var(--panel) !important; border-right: 1px solid var(--line) !important;
  }
  section[data-testid="stSidebar"] .block-container { padding: 20px 12px !important; }

  [data-testid="stSidebarNavLink"], [data-testid="stNavLink"],
  [data-testid="stSidebarNav"] a {
    display: flex !important; align-items: center !important; gap: 12px !important;
    min-height: 48px !important; padding: 0 16px !important; margin: 4px 0 !important;
    border-radius: 6px !important; color: var(--ink-2) !important;
    font-family: var(--sans) !important; font-size: 18px !important;
    font-weight: 500 !important; text-decoration: none !important;
    box-shadow: none !important; transition: background-color 0.15s ease, color 0.15s ease !important;
  }
  [data-testid="stSidebarNavLink"] p, [data-testid="stNavLink"] p {
    font-size: 18px !important; font-weight: 500 !important; margin: 0 !important;
  }
  [data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"],
  [data-testid="stSidebarNav"] span[data-testid="stIconMaterial"],
  [data-testid="stIconMaterial"] {
    font-size: 24px !important; line-height: 1 !important;
  }
  [data-testid="stSidebarNavLink"]:hover, [data-testid="stNavLink"]:hover {
    background: var(--nav-hover-bg) !important; color: var(--ink) !important;
  }
  [data-testid="stSidebarNavLink"][aria-current="page"],
  [data-testid="stNavLink"][aria-current="page"] {
    background: var(--nav-active-bg) !important; color: var(--blue) !important;
    border-left: 3px solid var(--blue) !important; font-weight: 600 !important;
  }
  [data-testid="stSidebarNavLink"][aria-current="page"] p,
  [data-testid="stNavLink"][aria-current="page"] p { font-weight: 600 !important; color: var(--blue) !important; }

  .omr-side-template {
    border-top: 1px solid var(--line); margin-top: 16px; padding-top: 16px;
    font-size: 14px !important; color: var(--ink-2) !important; line-height: 1.5 !important;
  }
  .omr-side-template strong { color: var(--ink) !important; font-size: 16px !important; font-weight: 700 !important; }

  /* Typography */
  h1, h2, h3, h4 { font-family: var(--sans) !important; color: var(--ink) !important;
                   letter-spacing: -0.01em !important; font-weight: 700 !important; }
  h1 { font-size: 34px !important; }
  h2 { font-size: 34px !important; line-height: 1.2 !important; }
  h3 { font-size: 24px !important; }
  h4 { font-size: 20px !important; }
  p, li, span, div[data-testid="stMarkdownContainer"] p {
    font-size: 17px !important; color: var(--ink) !important; line-height: 1.6 !important;
  }
  .stCaption, [data-testid="stCaptionContainer"], .omr-muted {
    font-size: 15px !important; color: var(--ink-2) !important; line-height: 1.5 !important;
  }
  [data-testid="stWidgetLabel"] p, label {
    font-size: 16.5px !important; font-weight: 500 !important; color: var(--ink) !important;
  }
  code, pre, kbd, .omr-mono, .omr-nim, .omr-num { font-family: var(--mono) !important; }
  .omr-nim { font-size: 32px !important; font-weight: 700 !important; letter-spacing: 0.02em !important; }
  .omr-num { font-variant-numeric: tabular-nums !important; text-align: right !important; }

  /* Panels & metrics */
  [data-testid="stContainer"], .omr-panel {
    background: var(--panel) !important; border: 1px solid var(--line) !important;
    border-radius: 8px !important; padding: 24px !important; box-shadow: none !important;
  }
  div[data-testid="stMetric"] { background: var(--panel) !important;
    border: 1px solid var(--line) !important; border-radius: 8px !important;
    padding: 18px !important; box-shadow: none !important; }
  div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-size: 36px !important; font-weight: 700 !important; color: var(--ink) !important;
  }
  div[data-testid="stMetric"] [data-testid="stMetricLabel"] {
    font-size: 15px !important; color: var(--ink-2) !important;
  }
  hr, [data-testid="stDivider"] { border-color: var(--line) !important; }

  /* Buttons: base, hover, active, disabled */
  .stButton > button, .stDownloadButton > button, .stLinkButton > a,
  [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"] {
    min-height: 48px !important; border-radius: 7px !important;
    border: 1px solid var(--line) !important; background: var(--panel) !important;
    color: var(--ink) !important; font-weight: 600 !important; font-size: 17px !important;
    font-family: var(--sans) !important; box-shadow: 0 1px 2px rgba(17, 24, 39, 0.04) !important;
    padding: 9px 18px !important; cursor: pointer !important;
    transition: background-color 0.15s ease, border-color 0.15s ease,
                color 0.15s ease, box-shadow 0.15s ease, transform 0.08s ease !important;
  }

  /* Secondary hover & active */
  .stButton > button:hover:not(:disabled),
  .stDownloadButton > button:hover:not(:disabled),
  .stLinkButton > a:hover,
  [data-testid="stBaseButton-secondary"]:hover:not(:disabled) {
    background: var(--nav-active-bg) !important;
    border-color: var(--blue) !important;
    color: var(--blue) !important;
    box-shadow: 0 2px 8px rgba(30, 64, 175, 0.14) !important;
  }
  .stButton > button:hover:not(:disabled) p,
  .stButton > button:hover:not(:disabled) span,
  .stDownloadButton > button:hover:not(:disabled) p,
  .stDownloadButton > button:hover:not(:disabled) span,
  [data-testid="stBaseButton-secondary"]:hover:not(:disabled) p,
  [data-testid="stBaseButton-secondary"]:hover:not(:disabled) span {
    color: var(--blue) !important;
  }
  .stButton > button:active:not(:disabled),
  .stDownloadButton > button:active:not(:disabled),
  .stLinkButton > a:active,
  [data-testid="stBaseButton-secondary"]:active:not(:disabled) {
    background: #DBEAFE !important;
    border-color: var(--blue-hover) !important;
    transform: translateY(1px) scale(0.985) !important;
    box-shadow: none !important;
  }

  /* Primary base, hover & active */
  .stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"],
  [data-testid="stBaseButton-primary"] {
    background: var(--blue) !important; border-color: var(--blue) !important;
    color: #FFFFFF !important; box-shadow: 0 1px 3px rgba(30, 64, 175, 0.20) !important;
  }
  .stButton > button[kind="primary"]:hover:not(:disabled),
  .stDownloadButton > button[kind="primary"]:hover:not(:disabled),
  [data-testid="stBaseButton-primary"]:hover:not(:disabled) {
    background: var(--blue-hover) !important; border-color: var(--blue-hover) !important;
    color: #FFFFFF !important; box-shadow: 0 4px 12px rgba(30, 64, 175, 0.28) !important;
  }
  .stButton > button[kind="primary"]:active:not(:disabled),
  .stDownloadButton > button[kind="primary"]:active:not(:disabled),
  [data-testid="stBaseButton-primary"]:active:not(:disabled) {
    background: var(--blue-active) !important; border-color: var(--blue-active) !important;
    transform: translateY(1px) scale(0.985) !important; box-shadow: none !important;
  }
  .stButton > button[kind="primary"] p, .stButton > button[kind="primary"] span,
  .stButton > button[kind="primary"]:hover p, .stButton > button[kind="primary"]:hover span,
  .stDownloadButton > button[kind="primary"] p, .stDownloadButton > button[kind="primary"] span,
  .stDownloadButton > button[kind="primary"]:hover p, .stDownloadButton > button[kind="primary"]:hover span,
  [data-testid="stBaseButton-primary"] p, [data-testid="stBaseButton-primary"] span,
  [data-testid="stBaseButton-primary"]:hover p, [data-testid="stBaseButton-primary"]:hover span {
    color: #FFFFFF !important;
  }

  /* Focus ring & disabled */
  .stButton > button:focus-visible, .stDownloadButton > button:focus-visible {
    outline: 2px solid var(--blue) !important; outline-offset: 2px !important;
  }
  .stButton > button:disabled, .stDownloadButton > button:disabled,
  [data-testid="stBaseButton-primary"]:disabled, [data-testid="stBaseButton-secondary"]:disabled {
    opacity: 0.45 !important; cursor: not-allowed !important;
    box-shadow: none !important; transform: none !important;
  }

  /* Toast pop-up notification (shell.flash) */
  [data-testid="stToast"] {
    background: var(--panel) !important;
    border: 1px solid var(--line) !important;
    border-left: 4px solid var(--green) !important;
    border-radius: 8px !important;
    box-shadow: 0 8px 24px rgba(17, 24, 39, 0.14) !important;
    padding: 14px 18px !important;
  }
  [data-testid="stToast"] p, [data-testid="stToast"] div {
    font-size: 16px !important; font-weight: 500 !important; color: var(--ink) !important;
  }

  /* Inputs, selects, radio */
  .stTextInput > div > div > input, .stTextArea > div > div > textarea,
  .stNumberInput > div > div > input, .stSelectbox > div > div > div,
  .stRadio label, .stCheckbox label {
    font-size: 17px !important; color: var(--ink) !important;
  }
  .stTextInput > div > div > input, .stTextArea > div > div > textarea,
  .stNumberInput > div > div > input, .stSelectbox > div > div > div {
    border: 1px solid var(--line) !important; border-radius: 7px !important;
    background: transparent !important; min-height: 48px !important;
  }
  textarea, .stTextArea textarea { font-size: 17px !important; line-height: 1.5 !important; }
  [data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
  [data-testid="stNumberInputRootElement"], [data-testid="stNumberInputContainer"],
  [data-testid="stSelectboxRootElement"], [data-testid$="RootElement"],
  .react-aria-ComboBox > div {
    background: var(--panel) !important; border: 1px solid var(--line) !important;
    border-radius: 7px !important; box-shadow: none !important; min-height: 48px !important;
  }
  .stNumberInput button { background: transparent !important; color: var(--ink) !important;
                          border-color: var(--line) !important; }
  input[type="radio"], input[type="checkbox"] { accent-color: var(--blue) !important; }
  [data-testid="stFileUploaderDropzone"] { background: var(--panel) !important;
    border: 1px dashed var(--line) !important; border-radius: 8px !important; }
  [data-testid="stFileUploader"] p, [data-testid="stFileUploaderDropzone"] p,
  [data-testid="stFileUploaderFileName"] { font-size: 15px !important; color: var(--ink-2) !important; }

  /* Tabs & expanders */
  [data-testid="stTabs"] [data-testid="stTab"],
  .stTabs [data-baseweb="tab"] {
    font-size: 17px !important; color: var(--ink-2) !important; font-weight: 600 !important;
    border-bottom: 2px solid transparent !important; background: transparent !important;
    border-radius: 0 !important; padding: 12px 20px !important;
    transition: color 0.15s ease, border-color 0.15s ease !important;
  }
  [data-testid="stTabs"] [data-testid="stTab"]:hover,
  .stTabs [data-baseweb="tab"]:hover {
    color: var(--ink) !important;
  }
  [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
  .stTabs [data-baseweb="tab"][aria-selected="true"] {
    color: var(--blue) !important; border-bottom-color: var(--blue) !important;
  }
  [data-testid="stExpander"] summary p,
  [data-testid="stExpander"] summary span { font-size: 17px !important; font-weight: 600 !important; }

  /* Alerts */
  div[data-testid="stAlert"], [data-testid="stAlertContainer"] {
    background: var(--panel) !important; border: 1px solid var(--line) !important;
    border-left: 4px solid var(--line) !important; border-radius: 7px !important;
    box-shadow: none !important;
  }
  div[data-testid="stAlert"] p, [data-testid="stAlertContainer"] p {
    font-size: 17px !important; color: var(--ink) !important;
  }
  [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) [data-testid="stAlertContainer"] {
    border-left-color: var(--red) !important;
  }
  [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) [data-testid="stAlertContainer"] {
    border-left-color: var(--orange) !important;
  }
  [data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) [data-testid="stAlertContainer"] {
    border-left-color: var(--green) !important;
  }
  [data-testid="stAlert"]:has([data-testid="stAlertContentInfo"]) [data-testid="stAlertContainer"] {
    border-left-color: var(--blue) !important;
  }

  /* Dataframe */
  [data-testid="stDataFrame"] { font-size: 16px !important; }
  [data-testid="stDataFrame"] [role="row"] { min-height: 40px !important; }
  [data-testid="stDataFrame"] td { padding: 8px 10px !important; }
  .omr-table th, [data-testid="stDataFrame"] th {
    font-weight: 700 !important; color: var(--ink) !important;
    border-bottom: 1px solid var(--line) !important;
  }

  /* Dashboard & result building blocks */
  .omr-panel-title { font-size: 24px !important; font-weight: 700 !important; margin: 0 0 8px !important; }
  .omr-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 20px; }
  .omr-stepper { display: flex; margin-top: 24px; border: 1px solid var(--line);
                 border-radius: 8px; overflow: hidden; background: var(--panel); }
  .omr-step { flex: 1 1 0; padding: 14px 16px; font-size: 16px; color: var(--ink-2);
              border-right: 1px solid var(--line); }
  .omr-step:last-child { border-right: 0; }
  .omr-step-current { color: var(--blue); font-weight: 700;
                      box-shadow: inset 0 3px 0 var(--blue); }
  .omr-legend { display: flex; flex-wrap: wrap; gap: 16px; font-size: 15px; color: var(--ink-2); margin-top: 10px; }
  .omr-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }
  .omr-dot-green { background: var(--green); }
  .omr-dot-red { background: var(--red); }
  .omr-dot-yellow { background: #EAB308; }
  .omr-key-grid { display: flex; flex-wrap: wrap; gap: 8px;
                  font-family: var(--mono) !important; font-size: 16px !important; }
  .omr-key-cell { padding: 8px 12px; border: 1px solid var(--line);
                  border-radius: 6px; background: var(--panel);
                  font-family: var(--mono) !important; font-size: 16px !important; }
  .omr-valid { color: var(--green) !important; }
  .omr-review { color: var(--orange) !important; }
  .omr-error { color: var(--red) !important; }

  @media (max-width: 640px) {
    .block-container { padding: 14px 12px 32px !important; }
    section[data-testid="stSidebar"], [data-testid="stSidebar"] {
      width: 100% !important; min-width: 0 !important;
    }
    .omr-stepper { flex-direction: column; }
    .omr-step { border-right: 0; border-bottom: 1px solid var(--line); }
    .omr-step:last-child { border-bottom: 0; }
    .stButton > button, .stDownloadButton > button { width: 100% !important; }
    [data-testid="stContainer"], .omr-panel { padding: 16px !important; }
  }
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)