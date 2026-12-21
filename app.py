"""
Sistem Pembuat Lembar Ujian dan Penilaian OMR
Titik masuk aplikasi: mengatur tampilan, sidebar navigasi, lalu menjalankan halaman.
"""
import streamlit as st

from modules import navigasi

navigasi.setup_app()

PAGES = [
    st.Page("pages/beranda.py", title="Beranda", icon=":material/home:", url_path="beranda"),
    st.Page("pages/template_ujian.py", title="Template Ujian", icon=":material/tune:", url_path="template-ujian"),
    st.Page("pages/lembar_jawaban.py", title="Lembar Jawaban", icon=":material/print:", url_path="lembar-jawaban"),
    st.Page("pages/pemindai.py", title="Pindai & Nilai", icon=":material/document_scanner:", url_path="pemindai"),
    st.Page("pages/hasil_laporan.py", title="Hasil & Laporan", icon=":material/bar_chart:", url_path="hasil-laporan"),
    st.Page("pages/riwayat.py", title="Riwayat", icon=":material/history:", url_path="riwayat"),
    st.Page("pages/pengaturan.py", title="Pengaturan", icon=":material/settings:", url_path="pengaturan"),
]

nav = st.navigation(PAGES, position="sidebar")
nav.run()
