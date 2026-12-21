"""
Report generation module. Creates PDF and other export reports.
"""
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle,
    Paragraph, Spacer, Image as RLImage
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from io import BytesIO
from datetime import datetime
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)


class ReportGenerator:
    def generate_pdf_report(self, grading_result, include_question_detail: bool = True) -> bytes:
        """Generate a single-student PDF grading report."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4,
            rightMargin=20 * mm, leftMargin=20 * mm,
            topMargin=20 * mm, bottomMargin=20 * mm
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle('Title', parent=styles['Title'], fontSize=16, spaceAfter=6)
        heading_style = ParagraphStyle('Heading', parent=styles['Heading2'], fontSize=12, spaceAfter=4)
        normal_style = styles['Normal']

        story = []

        # Header
        story.append(Paragraph('LAPORAN HASIL UJIAN', title_style))
        story.append(Paragraph('OMR Exam Generator & Auto Grading System', normal_style))
        story.append(Spacer(1, 6 * mm))

        # Student info table
        info_data = [
            ['Mata Ujian:', grading_result.exam_title],
            ['Sumber:', getattr(grading_result, 'source_image', '-') or '-'],
            ['Tanggal Proses:', datetime.now().strftime('%d %B %Y, %H:%M')],
            ['Status:', grading_result.processing_status.upper()],
        ]
        info_table = Table(info_data, colWidths=[50 * mm, 120 * mm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.lightgrey]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('PADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(info_table)
        story.append(Spacer(1, 6 * mm))

        # Score summary table
        story.append(Paragraph('RINGKASAN NILAI', heading_style))
        score_data = [
            ['Total Soal', 'Benar', 'Salah', 'Kosong', 'Ganda/Ragu', 'Skor', 'Persentase'],
            [
                str(grading_result.total_questions),
                str(grading_result.correct),
                str(grading_result.incorrect),
                str(grading_result.blank),
                str(grading_result.multiple + grading_result.uncertain),
                f'{grading_result.score:.1f}',
                f'{grading_result.percentage:.1f}%'
            ]
        ]
        score_table = Table(score_data, colWidths=[25 * mm] * 7)
        score_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2E4057')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('PADDING', (0, 0), (-1, -1), 5),
            ('BACKGROUND', (5, 1), (6, 1), colors.HexColor('#E8F5E9')),
        ]))
        story.append(score_table)
        story.append(Spacer(1, 6 * mm))

        # Per-question detail table
        if include_question_detail and grading_result.question_results:
            story.append(Paragraph('DETAIL PER SOAL', heading_style))
            detail_data = [['No', 'Kunci', 'Jawaban', 'Status', 'Kepercayaan']]

            status_map = {
                'correct': 'Benar ✓',
                'incorrect': 'Salah ✗',
                'blank': 'Kosong',
                'multiple': 'Ganda',
                'uncertain': 'Tidak Pasti'
            }
            status_bg = {
                'correct': colors.HexColor('#E8F5E9'),
                'incorrect': colors.HexColor('#FFEBEE'),
                'blank': colors.HexColor('#F5F5F5'),
                'multiple': colors.HexColor('#FFF3E0'),
                'uncertain': colors.HexColor('#FFF9C4'),
            }

            for qr in grading_result.question_results:
                manual = ' (Koreksi)' if qr.manually_corrected else ''
                detail_data.append([
                    str(qr.question_num),
                    qr.correct_answer,
                    (qr.student_answer or '-') + manual,
                    status_map.get(qr.status, qr.status),
                    f'{qr.confidence:.0%}'
                ])

            detail_table = Table(
                detail_data,
                colWidths=[15 * mm, 20 * mm, 25 * mm, 35 * mm, 30 * mm]
            )
            detail_style = [
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2E4057')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('PADDING', (0, 0), (-1, -1), 3),
            ]
            for i, qr in enumerate(grading_result.question_results, start=1):
                bg = status_bg.get(qr.status, colors.white)
                detail_style.append(('BACKGROUND', (0, i), (-1, i), bg))

            detail_table.setStyle(TableStyle(detail_style))
            story.append(detail_table)

        # Footer
        story.append(Spacer(1, 10 * mm))
        story.append(Paragraph(
            f'Dibuat oleh OMR Exam Generator & Auto Grading System | '
            f'{datetime.now().strftime("%d/%m/%Y %H:%M")}',
            ParagraphStyle('Footer', parent=normal_style, fontSize=7, textColor=colors.grey)
        ))

        doc.build(story)
        return buffer.getvalue()

    def generate_batch_report(self, grading_results: list) -> bytes:
        """Generate aggregate class report PDF."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4,
            rightMargin=20 * mm, leftMargin=20 * mm,
            topMargin=20 * mm, bottomMargin=20 * mm
        )

        styles = getSampleStyleSheet()
        story = []

        story.append(Paragraph('LAPORAN HASIL UJIAN KELAS', styles['Title']))
        story.append(Paragraph(
            f'Diproses: {datetime.now().strftime("%d %B %Y, %H:%M")}',
            styles['Normal']
        ))
        story.append(Spacer(1, 8 * mm))

        if not grading_results:
            story.append(Paragraph('Tidak ada data untuk dilaporkan.', styles['Normal']))
        else:
            total = len(grading_results)
            avg_pct = sum(r.get('percentage', 0) for r in grading_results) / total
            story.append(Paragraph(
                f'Total Peserta: {total} | Rata-rata: {avg_pct:.1f}%',
                styles['Normal']
            ))
            story.append(Spacer(1, 4 * mm))

            table_data = [['Sumber', 'Benar', 'Salah', 'Kosong', 'Skor', 'Persentase', 'Status']]
            for r in grading_results:
                table_data.append([
                    r.get('source_file', '-'),
                    str(r.get('correct', 0)),
                    str(r.get('incorrect', 0)),
                    str(r.get('blank', 0)),
                    f"{r.get('score', 0):.1f}",
                    f"{r.get('percentage', 0):.1f}%",
                    r.get('processing_status', '-')
                ])

            tbl = Table(
                table_data,
                colWidths=[25 * mm, 20 * mm, 20 * mm, 20 * mm, 20 * mm, 25 * mm, 25 * mm]
            )
            tbl.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2E4057')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('PADDING', (0, 0), (-1, -1), 4),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F5F5F5')]),
            ]))
            story.append(tbl)

        doc.build(story)
        return buffer.getvalue()
