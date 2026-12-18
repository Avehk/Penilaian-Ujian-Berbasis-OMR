"""
pdf_generator.py - ReportLab-based PDF answer-sheet generator for the OMR
Exam Generator & Auto Grading System.

Generates print-ready A4 answer sheets with:
  - 4 registration markers at corners (for alignment)
  - Student NIM section (exactly 7 digits, bubbles 0-9 per digit)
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
    COLUMN_H_GAP, MARGIN_BOTTOM, MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP,
    MARKER_INSET, MARKER_SIZE, NIM_NUM_DIGITS, NIM_OPTIONS, NUM_COLUMNS,
    PAGE_HEIGHT, PAGE_WIDTH,
)
from modules.template_builder import ExamTemplate


@dataclass
class AnswerSheetLayout:
    """Bubble coordinates in ReportLab points (origin bottom-left)."""
    page_width: float = PAGE_WIDTH
    page_height: float = PAGE_HEIGHT
    nim_bubble_coords: Dict[int, List[Tuple[float, float]]] = field(default_factory=dict)
    question_bubble_coords: Dict[int, List[Tuple[float, float]]] = field(default_factory=dict)
    registration_markers: List[Tuple[float, float]] = field(default_factory=list)
    bubble_diameter: float = 18.0
    ans_bubble_radius: float = 9.0
    nim_bubble_radius: float = 7.5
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

    # Larger bubbles for easier filling and detection (incl. ticks/anomalies)
    NIM_BUBBLE_R = 7.8
    NIM_COL_GAP = 54.0
    NIM_ROW_GAP = 17.5
    NIM_BLOCK_TOP_PAD = 36.0
    NIM_BLOCK_BOTTOM_PAD = 12.0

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
        self._draw_nim(c, layout)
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
            nim_bubble_radius=self.NIM_BUBBLE_R,
            marker_inset=MARKER_INSET, marker_size=MARKER_SIZE,
        )
        self._compute_markers(layout)
        self._compute_nim(layout)
        self._compute_questions(layout, template)
        return layout

    @property
    def _usable_w(self) -> float:
        return PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT

    def _header_bottom_y(self) -> float:
        return PAGE_HEIGHT - MARGIN_TOP - 54.0

    def _nim_top_y(self) -> float:
        return self._header_bottom_y() - 10.0

    def _nim_height(self) -> float:
        return self.NIM_BLOCK_TOP_PAD + (len(NIM_OPTIONS) - 1) * self.NIM_ROW_GAP + self.NIM_BLOCK_BOTTOM_PAD + self.NIM_BUBBLE_R * 2

    def _nim_bottom_y(self) -> float:
        return self._nim_top_y() - self._nim_height()

    def _questions_top_y(self) -> float:
        return self._nim_bottom_y() - 18.0

    def _compute_markers(self, layout: AnswerSheetLayout):
        s = MARKER_SIZE
        i = MARKER_INSET
        # store marker RECT origins (bottom-left of marker square) in PDF coords
        layout.registration_markers = [
            (i, i), (PAGE_WIDTH - i - s, i),
            (i, PAGE_HEIGHT - i - s), (PAGE_WIDTH - i - s, PAGE_HEIGHT - i - s),
        ]

    def _compute_nim(self, layout: AnswerSheetLayout):
        top = self._nim_top_y()
        total_w = (NIM_NUM_DIGITS - 1) * self.NIM_COL_GAP
        start_x = PAGE_WIDTH / 2 - total_w / 2
        first_row_cy = top - self.NIM_BLOCK_TOP_PAD
        layout.nim_bubble_coords = {}
        for d in range(NIM_NUM_DIGITS):
            cx = start_x + d * self.NIM_COL_GAP
            coords = []
            for oi, _ in enumerate(NIM_OPTIONS):
                cy = first_row_cy - oi * self.NIM_ROW_GAP
                coords.append((cx, cy))
            layout.nim_bubble_coords[d] = coords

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

    def _draw_nim(self, c: rl_canvas.Canvas, layout: AnswerSheetLayout):
        top = self._nim_top_y()
        bottom = self._nim_bottom_y()
        c.setStrokeColor(colors.HexColor("#9aa4b2"))
        c.setLineWidth(0.8)
        c.roundRect(MARGIN_LEFT, bottom, self._usable_w, top - bottom, 6, fill=0, stroke=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", self.SECTION_FONT)
        c.drawString(MARGIN_LEFT + 10, top - 14, f"NIM ({NIM_NUM_DIGITS} digit)")
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(MARGIN_LEFT + 90, top - 14, "Isi satu bulatan per kolom (0-9). Boleh coret tebal / isi penuh.")
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 8)
        for d, coords in layout.nim_bubble_coords.items():
            if coords:
                c.drawCentredString(coords[0][0], top - 27, f"D{d+1}")
        if layout.nim_bubble_coords:
            first = layout.nim_bubble_coords[0]
            label_x = first[0][0] - self.NIM_BUBBLE_R - 12
            c.setFont("Helvetica", 7.5)
            c.setFillColor(colors.HexColor("#333333"))
            for oi, opt in enumerate(NIM_OPTIONS):
                cy = first[oi][1]
                c.drawRightString(label_x, cy - 2.8, opt)
        for _, coords in layout.nim_bubble_coords.items():
            for (cx, cy) in coords:
                self._bubble(c, cx, cy, self.NIM_BUBBLE_R)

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
