"""
OMR Exam Generator & Auto Grading System
Main application entry point (Dashboard).

Navigation is handled by Streamlit's built-in "Pages" dropdown from the
pages/ folder. Every page uses modules.shell for a consistent look.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from modules import shell

shell.run_page("dashboard")
