"""
config.py - Central configuration for the OMR Exam Generator & Auto Grading System.

All tuneable constants, layout parameters, path definitions, and processing
settings live here so every other module can import from a single source of
truth.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Project root & data directories
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

TEMPLATES_DIR = DATA_DIR / "templates"
RESULTS_DIR = DATA_DIR / "results"
SCANS_DIR = DATA_DIR / "scans"
EXPORTS_DIR = DATA_DIR / "exports"

# Create directories on import so the rest of the application never has to
# worry about missing parent folders.
for _dir in (TEMPLATES_DIR, RESULTS_DIR, SCANS_DIR, EXPORTS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Schema versioning
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "1.0"

# ---------------------------------------------------------------------------
# Supported answer options
# ---------------------------------------------------------------------------

SUPPORTED_OPTIONS = ("A", "B", "C", "D", "E")

# ---------------------------------------------------------------------------
# OMR recognition thresholds
# ---------------------------------------------------------------------------

# Fraction of a bubble's area that must be filled to count as "marked".
BUBBLE_FILL_THRESHOLD = 0.35

# Extra pixels added around a detected bubble circle before sampling its fill
# ratio.  Keeps slight detection offsets from under-counting filled pixels.
BUBBLE_MARGIN = 2

# Minimum and maximum bubble radius (in pixels at 200 DPI) accepted during
# contour / Hough-circle detection.
BUBBLE_MIN_RADIUS = 8
BUBBLE_MAX_RADIUS = 30

# How closely the detected circle's aspect ratio must match a perfect circle
# (0 = any shape, 1 = perfect circle).
BUBBLE_CIRCULARITY_THRESHOLD = 0.75

# ---------------------------------------------------------------------------
# Confidence thresholds
# ---------------------------------------------------------------------------

CONFIDENCE_HIGH = 0.7
CONFIDENCE_MEDIUM = 0.4
CONFIDENCE_LOW = 0.0

# ---------------------------------------------------------------------------
# A4 PDF layout configuration (all measurements in ReportLab points, 1 pt = 1/72 inch)
# ---------------------------------------------------------------------------

# A4 page dimensions
PAGE_WIDTH = 595.27   # points  (~210 mm)
PAGE_HEIGHT = 841.89  # points  (~297 mm)

# Page margins
MARGIN_LEFT = 36.0    # points  (~12.7 mm)
MARGIN_RIGHT = 36.0
MARGIN_TOP = 28.0
MARGIN_BOTTOM = 28.0

# Bubble geometry (target ~5-6mm diameter => 14-17pt)
BUBBLE_DIAMETER = 16.0   # points  (~5.6 mm)
BUBBLE_RADIUS = BUBBLE_DIAMETER / 2
BUBBLE_H_SPACING = 24.0  # horizontal centre-to-centre spacing between options
BUBBLE_V_SPACING = 20.0  # vertical   centre-to-centre spacing between questions

# Column layout for answer questions (3 columns across the page)
NUM_COLUMNS = 3
COLUMN_H_GAP = 14.0  # gap between columns

# Maximum questions per A4 sheet (3 columns x 20 rows = 60)
MAX_QUESTIONS = 60

# Header area height (reserved at the top of the answer sheet)
HEADER_HEIGHT = 62.0  # points

# NIM (student ID) section height
NIM_SECTION_HEIGHT = 172.0  # points

# Instructions section height
INSTRUCTIONS_HEIGHT = 22.0  # points

# Registration marker size and inset from page edge
MARKER_SIZE = 30.0    # points  (larger square for reliable corner detection)
MARKER_INSET = 16.0   # points  (distance from page edge to marker outer corner)

# ---------------------------------------------------------------------------
# NIM (Nomor Induk Mahasiswa / student ID) configuration
# ---------------------------------------------------------------------------

NIM_NUM_DIGITS = 7
NIM_OPTIONS = tuple(str(d) for d in range(10))   # ("0", "1", …, "9")
NIM_DIGIT_H_SPACING = 46.0  # horizontal spacing between digit columns
NIM_OPTION_V_SPACING = 15.0  # vertical spacing between digit option bubbles

# ---------------------------------------------------------------------------
# Default scoring rules
# ---------------------------------------------------------------------------

SCORING_CORRECT = 1
SCORING_INCORRECT = 0
SCORING_BLANK = 0
SCORING_AMBIGUOUS = 0

# ---------------------------------------------------------------------------
# Processing modes
# ---------------------------------------------------------------------------

PROCESSING_MODE_SIMPLE = "simple"
PROCESSING_MODE_FULL = "full_visualization"

PROCESSING_MODES = (PROCESSING_MODE_SIMPLE, PROCESSING_MODE_FULL)

# ---------------------------------------------------------------------------
# Annotation colours  (BGR order — OpenCV convention)
# ---------------------------------------------------------------------------

COLOR_GREEN = (0, 255, 0)      # correct answer
COLOR_RED = (0, 0, 255)        # wrong answer
COLOR_YELLOW = (0, 255, 255)   # ambiguous / multiple marks
COLOR_GRAY = (128, 128, 128)   # blank / unanswered

# ---------------------------------------------------------------------------
# Image quality thresholds
# ---------------------------------------------------------------------------

BLUR_LAPLACIAN_THRESHOLD = 100   # variance below this → image considered blurry
BRIGHTNESS_DARK_THRESHOLD = 50   # mean pixel value below this → image too dark
MIN_IMAGE_WIDTH = 400            # pixels
MIN_IMAGE_HEIGHT = 400           # pixels

# ---------------------------------------------------------------------------
# DPI settings
# ---------------------------------------------------------------------------

DEFAULT_SCAN_DPI = 200   # expected DPI of scanned answer sheets
PDF_RENDER_DPI = 72      # ReportLab's internal point-to-inch ratio

# Conversion factor: multiply PDF points by this to get pixels at DEFAULT_SCAN_DPI
POINTS_TO_PIXELS = DEFAULT_SCAN_DPI / PDF_RENDER_DPI
