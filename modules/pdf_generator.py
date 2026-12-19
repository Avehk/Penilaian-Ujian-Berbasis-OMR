"""
pdf_generator.py - ReportLab-based PDF answer-sheet generator for the OMR
Exam Generator & Auto Grading System.

Generates print-ready A4 answer sheets with:
  - 4 registration markers at corners (for alignment)
  - Compact hand-written identity boxes for Nama and Kelas
  - Answer bubble grid in 3 columns
  - Clean header and instructions

All bubble coordinates are stored in AnswerSheetLayout (ReportLab points,
origin bottom-left) and MUST match what is drawn.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

from modules.config import (
    COLUMN_H_GAP, IDENTITY_FIELDS, MARGIN_BOTTOM, MARGIN_LEFT, MARGIN_RIGHT,
    MARGIN_TOP, MARKER_INSET, MARKER_SIZE, NUM_COLUMNS, PAGE_HEIGHT, PAGE_WIDTH,
)
from modules.template_builder import ExamTemplate


@dataclass
class AnswerSheetLayout:
    """Bubble coordinates in ReportLab points (origin bottom-left)."""
    page_width: float = PAGE_WIDTH
    page_height: float = PAGE_HEIGHT
    identity_boxes: Dict[str, Tuple[float, float, float, float]] = field(default_factory=dict)
    question_bubble_coords: Dict[int, List[Tuple[float, float]]] = field(default_factory=dict)
    registration_markers: List[Tuple[float, float]] = field(default_factory=list)
    bubble_diameter: float = 18.0
    ans_bubble_radius: float = 9.0
    # marker geometry for alignment
    marker_inset: float = MARKER_INSET
    marker_size: float = MARKER_SIZE


class PDFGenerator:
    """Generates A4 OMR answer sheets with larger, clearer bubbles."""

    HEADER_TOP_GAP = 14
    TITLE_FONT = 15
    META_FONT = 8.5
    SECTION_FONT = 9.5
    QNUM_FONT = 8.0

    # Compact identity panel: Nama and Kelas sit side by side so neither box
    # wastes a full row of handwritten space. The reserved block height keeps
    # the answer grid at a position that calibrates reliably from the markers.
    IDENTITY_BLOCK_HEIGHT = 110.0
    # The visible border hugs the label and the two 36 pt boxes, sits just below
    # the header, and the answer grid rises with it. Grading derives bubble
    # positions from this layout, so generated sheets and scans stay in sync.
    IDENTITY_PANEL_HEIGHT = 74.0
    IDENTITY_PANEL_OFFSET = 12.0
    IDENTITY_PANEL_INSET = 6.0
    IDENTITY_TOP_PAD = 28.0
    IDENTITY_BOX_H = 36.0
    IDENTITY_BOX_GAP = 16.0
    IDENTITY_INSET = 12.0

    ANS_BUBBLE_R = 9.5
    ANS_H_GAP = 27.0
    ANS_V_GAP = 23.0
    ANS_COL_HEADER_GAP = 14.0
    QNUM_AREA_W = 24.0

    def generate_answer_sheet(
        self, template: ExamTemplate, output_path: Optional[str | Path] = None
    ) -> Tuple[bytes, AnswerSheetLayout]:
        layout = self.get_layout_config(template)
        buf = io.BytesIO()
        c = rl_canvas.Canvas(buf, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
        c.setTitle(template.title or "Answer Sheet")
        c.setAuthor("OMR Exam Generator & Auto Grading System")
        self._draw_registration_markers(c)
        self._draw_header(c, template)
        self._draw_identity(c, layout)
        self._draw_questions(c, template, layout)
        self._draw_footer_instructions(c, template)
        c.save()
        pdf_bytes = buf.getvalue()
        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(pdf_bytes)
        return pdf_bytes, layout

    def get_layout_config(self, template: ExamTemplate) -> AnswerSheetLayout:
        layout = AnswerSheetLayout(
            page_width=PAGE_WIDTH, page_height=PAGE_HEIGHT,
            bubble_diameter=self.ANS_BUBBLE_R * 2,
            ans_bubble_radius=self.ANS_BUBBLE_R,
            marker_inset=MARKER_INSET, marker_size=MARKER_SIZE,
        )
        self._compute_markers(layout)
        self._compute_identity(layout)
        self._compute_questions(layout, template)
        return layout

    @property
    def _usable_w(self) -> float:
        return PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT

    def _header_bottom_y(self) -> float:
        return PAGE_HEIGHT - MARGIN_TOP - 54.0

    def _identity_top_y(self) -> float:
        return self._header_bottom_y() - 10.0

    def _identity_panel_top_y(self) -> float:
        return self._identity_top_y() - self.IDENTITY_PANEL_OFFSET

    def _identity_bottom_y(self) -> float:
        return self._identity_top_y() - self.IDENTITY_BLOCK_HEIGHT

    def _questions_top_y(self) -> float:
        return self._identity_bottom_y() - 18.0

    def _compute_markers(self, layout: AnswerSheetLayout):
        s = MARKER_SIZE
        i = MARKER_INSET
        # store marker RECT origins (bottom-left of marker square) in PDF coords
        layout.registration_markers = [
            (i, i), (PAGE_WIDTH - i - s, i),
            (i, PAGE_HEIGHT - i - s), (PAGE_WIDTH - i - s, PAGE_HEIGHT - i - s),
        ]

    def _compute_identity(self, layout: AnswerSheetLayout):
        """Hand-written boxes: Nama and Kelas side by side in one compact row."""
        x = MARGIN_LEFT + self.IDENTITY_INSET
        usable = self._usable_w - self.IDENTITY_INSET * 2
        bottom = self._identity_panel_top_y() - self.IDENTITY_TOP_PAD - self.IDENTITY_BOX_H
        name_w = usable * 0.62
        class_x = x + name_w + self.IDENTITY_BOX_GAP
        class_w = usable - name_w - self.IDENTITY_BOX_GAP
        by_label = {
            "NAMA": (x, bottom, name_w, self.IDENTITY_BOX_H),
            "KELAS": (class_x, bottom, class_w, self.IDENTITY_BOX_H),
        }
        layout.identity_boxes = {
            label: by_label[label] for label in IDENTITY_FIELDS if label in by_label
        }

    def _compute_questions(self, layout: AnswerSheetLayout, template: ExamTemplate):
        n = max(1, int(template.num_questions))
        opts = max(2, int(template.num_options))
        top = self._questions_top_y() - self.ANS_COL_HEADER_GAP
        bottom_limit = MARGIN_BOTTOM + 18.0
        usable = self._usable_w
        col_w = (usable - (NUM_COLUMNS - 1) * COLUMN_H_GAP) / NUM_COLUMNS
        base, rem = divmod(n, NUM_COLUMNS)
        col_counts = [base + (1 if i < rem else 0) for i in range(NUM_COLUMNS)]

        layout.question_bubble_coords = {}
        q = 1
        for ci, count in enumerate(col_counts):
            col_left = MARGIN_LEFT + ci * (col_w + COLUMN_H_GAP)
            bubble_origin_x = col_left + self.QNUM_AREA_W + self.ANS_BUBBLE_R
            h_gap = self.ANS_H_GAP
            need = self.QNUM_AREA_W + self.ANS_BUBBLE_R * 2 + (opts - 1) * h_gap
            if need > col_w and opts > 1:
                h_gap = max(18.0, (col_w - self.QNUM_AREA_W - self.ANS_BUBBLE_R * 2) / (opts - 1))
            for r in range(count):
                cy = top - r * self.ANS_V_GAP
                if cy - self.ANS_BUBBLE_R < bottom_limit:
                    q += (count - r)
                    break
                coords = [(bubble_origin_x + oi * h_gap, cy) for oi in range(opts)]
                layout.question_bubble_coords[q] = coords
                q += 1
            else:
                continue

    def _draw_registration_markers(self, c: rl_canvas.Canvas):
        s = MARKER_SIZE
        i = MARKER_INSET
        # High-contrast filled square with inner cut for robust detection
        for (x, y) in [(i, i), (PAGE_WIDTH - i - s, i), (i, PAGE_HEIGHT - i - s), (PAGE_WIDTH - i - s, PAGE_HEIGHT - i - s)]:
            ring = s * 0.18
            core = s * 0.34
            c.setFillColor(colors.black)
            c.rect(x, y, s, s, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.rect(x + ring, y + ring, s - 2 * ring, s - 2 * ring, fill=1, stroke=0)
            c.setFillColor(colors.black)
            c.rect(x + core, y + core, s - 2 * core, s - 2 * core, fill=1, stroke=0)

    def _draw_header(self, c: rl_canvas.Canvas, template: ExamTemplate):
        c.setFillColor(colors.black)
        y = PAGE_HEIGHT - MARGIN_TOP - self.HEADER_TOP_GAP
        c.setFont("Helvetica-Bold", self.TITLE_FONT)
        c.drawCentredString(PAGE_WIDTH / 2, y, (template.title or "Lembar Jawaban Ujian").strip())
        c.setFont("Helvetica", self.META_FONT)
        c.setFillColor(colors.HexColor("#333333"))
        meta = f"Jumlah Soal: {template.num_questions}   |   Opsi: {', '.join(template.option_labels)}   |   OMR Auto Grading"
        c.drawCentredString(PAGE_WIDTH / 2, y - 14, meta)
        c.setStrokeColor(colors.black)
        c.setLineWidth(1)
        line_y = self._header_bottom_y() + 2
        c.line(MARGIN_LEFT, line_y, PAGE_WIDTH - MARGIN_RIGHT, line_y)

    def _draw_identity(self, c: rl_canvas.Canvas, layout: AnswerSheetLayout):
        top = self._identity_panel_top_y()
        panel_bottom = top - self.IDENTITY_PANEL_HEIGHT
        c.setStrokeColor(colors.HexColor("#9aa4b2"))
        c.setLineWidth(0.8)
        panel_x = MARGIN_LEFT + self.IDENTITY_PANEL_INSET
        c.roundRect(panel_x, panel_bottom,
                    self._usable_w - self.IDENTITY_PANEL_INSET * 2,
                    self.IDENTITY_PANEL_HEIGHT, 6, fill=0, stroke=1)

        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", self.SECTION_FONT)
        label_x = MARGIN_LEFT + self.IDENTITY_PANEL_INSET + 10
        c.drawString(label_x, top - 16, "DATA PESERTA")
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(label_x + 76, top - 16, "Isi kolom di bawah dengan tulisan yang jelas.")

        for label in IDENTITY_FIELDS:
            box = layout.identity_boxes.get(label)
            if not box:
                continue
            x, y, w, h = box
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#7b8794"))
            c.setLineWidth(0.9)
            c.rect(x, y, w, h, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#1f2937"))
            c.setFont("Helvetica-Bold", 8)
            c.drawString(x + 7, y + 8, label)

    def _draw_questions(self, c: rl_canvas.Canvas, template: ExamTemplate, layout: AnswerSheetLayout):
        n = max(1, int(template.num_questions))
        opts = max(2, int(template.num_options))
        labels = template.option_labels[:opts]
        usable = self._usable_w
        col_w = (usable - (NUM_COLUMNS - 1) * COLUMN_H_GAP) / NUM_COLUMNS
        base, rem = divmod(n, NUM_COLUMNS)
        col_counts = [base + (1 if i < rem else 0) for i in range(NUM_COLUMNS)]

        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(colors.black)
        q_start = 1
        for ci, count in enumerate(col_counts):
            if count <= 0:
                continue
            if q_start in layout.question_bubble_coords:
                coords = layout.question_bubble_coords[q_start]
                header_y = coords[0][1] + self.ANS_BUBBLE_R + 5
                for oi, (cx, _) in enumerate(coords):
                    if oi < len(labels):
                        c.drawCentredString(cx, header_y, labels[oi])
            q_start += count

        c.setFont("Helvetica", self.QNUM_FONT)
        for q in range(1, n + 1):
            coords = layout.question_bubble_coords.get(q)
            if not coords:
                continue
            first_cx, cy = coords[0]
            c.setFillColor(colors.black)
            c.drawRightString(first_cx - self.ANS_BUBBLE_R - 7, cy - 3, f"{q}.")
            for (cx, cy) in coords:
                self._bubble(c, cx, cy, self.ANS_BUBBLE_R)

        c.setStrokeColor(colors.HexColor("#d7dde6"))
        c.setLineWidth(0.5)
        top_sep = self._questions_top_y() + 4
        bot_sep = MARGIN_BOTTOM + 14
        for ci in range(1, NUM_COLUMNS):
            x = MARGIN_LEFT + ci * col_w + (ci - 1) * COLUMN_H_GAP + COLUMN_H_GAP / 2
            c.line(x, bot_sep, x, top_sep)

    def _draw_footer_instructions(self, c: rl_canvas.Canvas, template: ExamTemplate):
        text = (template.instructions or "").strip() or \
            "Isi bulatan dengan gelap/penuh. Jika coret/tanda tidak jelas, sistem akan tandai ragu untuk ditinjau."
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#444444"))
        if len(text) > 140:
            text = text[:139] + "…"
        c.drawCentredString(PAGE_WIDTH / 2, MARGIN_BOTTOM - 2, text)

    @staticmethod
    def _bubble(c: rl_canvas.Canvas, cx: float, cy: float, r: float):
        c.setLineWidth(1.0)
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.white)
        c.circle(cx, cy, r, fill=1, stroke=1)
