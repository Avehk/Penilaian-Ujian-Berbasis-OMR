"""
OMR Exam Generator & Auto Grading System
Entry point: configures the app, builds the sidebar navigation, runs a page.
"""
import streamlit as st

from modules import shell

shell.setup_app()

PAGES = [
    st.Page("pages/dashboard.py", title="Dashboard", icon=":material/home:", url_path="dashboard"),
    st.Page("pages/templates.py", title="Template", icon=":material/tune:", url_path="templates"),
    st.Page("pages/answer_sheet.py", title="Lembar Jawaban", icon=":material/print:", url_path="answer_sheet"),
    st.Page("pages/scanner.py", title="Scan & Grading", icon=":material/document_scanner:", url_path="scanner"),
    st.Page("pages/results.py", title="Hasil & Laporan", icon=":material/bar_chart:", url_path="results"),
    st.Page("pages/history.py", title="Riwayat", icon=":material/history:", url_path="history"),
    st.Page("pages/settings.py", title="Pengaturan", icon=":material/settings:", url_path="settings"),
]

nav = st.navigation(PAGES, position="sidebar")
nav.run()
