"""
Visualization module for OMR processing results.
Creates annotated images and intermediate processing displays.
"""
import cv2
import numpy as np
from typing import Dict, List, Tuple

# BGR colors. Overlay legend: green = filled, red = multiple/incorrect,
# yellow = blank, orange = uncertain.
COLOR_CORRECT = (60, 170, 60)      # Green - filled / correct
COLOR_INCORRECT = (50, 50, 220)    # Red - incorrect
COLOR_UNCERTAIN = (0, 140, 255)    # Orange - uncertain
COLOR_BLANK = (0, 200, 230)        # Yellow - blank
COLOR_MULTIPLE = (50, 50, 220)     # Red - multiple
COLOR_MARKER = (255, 120, 0)       # Blue-ish
COLOR_GUIDE = (210, 210, 210)      # Light gray

LEGEND = [
    (COLOR_CORRECT, "Terisi/Benar"),
    (COLOR_INCORRECT, "Salah"),
    (COLOR_MULTIPLE, "Ganda"),
    (COLOR_UNCERTAIN, "Ragu"),
    (COLOR_BLANK, "Kosong"),
]


class Visualizer:
    def annotate_answer_sheet(
        self,
        warped_color: np.ndarray,
        question_results,
        bubble_centers_map: Dict[int, List[Tuple[int, int]]],
        radius: int = 10,
        option_labels: List[str] = None,
        regions: List[Tuple[Tuple[int, int, int, int], str, Tuple[int, int, int]]] = None,
    ) -> np.ndarray:
        if warped_color is None:
            return np.zeros((100, 100, 3), dtype=np.uint8)
        annotated = warped_color.copy()
        if len(annotated.shape) == 2:
            annotated = cv2.cvtColor(annotated, cv2.COLOR_GRAY2BGR)
        option_labels = option_labels or ["A", "B", "C", "D", "E"]
        r = max(3, int(radius))

        # Optional region outlines: blue = NIM area, green = answer area.
        for (x0, y0, x1, y1), label, color in (regions or []):
            cv2.rectangle(annotated, (int(x0), int(y0)), (int(x1), int(y1)), color, 2)
            if label:
                (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                ty = max(th + 8, int(y0))
                cv2.rectangle(annotated, (int(x0), ty - th - 6), (int(x0) + tw + 10, ty), color, -1)
                cv2.putText(annotated, label, (int(x0) + 5, ty - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)

        for qr in question_results:
            q_num = qr.question_num
            centers = bubble_centers_map.get(q_num, [])
            if not centers:
                continue
            # guide rings
            for (cx, cy) in centers:
                cv2.circle(annotated, (int(cx), int(cy)), r, COLOR_GUIDE, 1)
            # q number
            cx0, cy0 = centers[0]
            cv2.putText(
                annotated, str(q_num),
                (int(cx0 - r - 18), int(cy0 + 4)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.32, (80, 80, 80), 1, cv2.LINE_AA,
            )
            # mark correct and student
            for i, (cx, cy) in enumerate(centers):
                lbl = option_labels[i] if i < len(option_labels) else str(i)
                cx, cy = int(cx), int(cy)
                if lbl == qr.correct_answer:
                    cv2.circle(annotated, (cx, cy), r + 2, COLOR_CORRECT, 2)
                if qr.student_answer and lbl == qr.student_answer:
                    if qr.is_correct:
                        cv2.circle(annotated, (cx, cy), r - 1, COLOR_CORRECT, -1)
                    elif qr.status == "multiple":
                        cv2.circle(annotated, (cx, cy), r - 1, COLOR_MULTIPLE, -1)
                    elif qr.status == "uncertain":
                        cv2.circle(annotated, (cx, cy), r - 1, COLOR_UNCERTAIN, -1)
                    else:
                        cv2.circle(annotated, (cx, cy), r - 1, COLOR_INCORRECT, -1)
            # flag multiple/uncertain near question
            if qr.status in ("multiple", "uncertain", "blank"):
                col = {"multiple": COLOR_MULTIPLE, "uncertain": COLOR_UNCERTAIN, "blank": COLOR_BLANK}[qr.status]
                cv2.putText(
                    annotated, qr.status[0].upper(),
                    (int(cx0 + r + 2), int(cy0 + 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.32, col, 1, cv2.LINE_AA,
                )

        self._draw_legend(annotated)
        return annotated

    def _draw_legend(self, image: np.ndarray):
        h, w = image.shape[:2]
        x, y = 8, h - 110
        cv2.rectangle(image, (x, y), (x + 150, y + 102), (255, 255, 255), -1)
        cv2.rectangle(image, (x, y), (x + 150, y + 102), (0, 0, 0), 1)
        cv2.putText(image, "Keterangan", (x + 8, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 0), 1, cv2.LINE_AA)
        for i, (col, lab) in enumerate(LEGEND):
            yy = y + 32 + i * 14
            cv2.rectangle(image, (x + 8, yy - 8), (x + 20, yy + 2), col, -1)
            cv2.putText(image, lab, (x + 26, yy + 1), cv2.FONT_HERSHEY_SIMPLEX, 0.34, (30, 30, 30), 1, cv2.LINE_AA)

    def draw_contours_debug(self, image: np.ndarray, contours) -> np.ndarray:
        if image is None:
            return np.zeros((100, 100, 3), dtype=np.uint8)
        out = image.copy()
        if len(out.shape) == 2:
            out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
        cv2.drawContours(out, contours, -1, (0, 220, 0), 1)
        return out

    def draw_paper_corners(self, image: np.ndarray, corners: np.ndarray) -> np.ndarray:
        if image is None:
            return np.zeros((100, 100, 3), dtype=np.uint8)
        out = image.copy()
        if len(out.shape) == 2:
            out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
        if corners is not None and len(corners) == 4:
            pts = corners.astype(int)
            cv2.polylines(out, [pts], True, (0, 180, 255), 2)
            for i, p in enumerate(pts):
                cv2.circle(out, tuple(p), 8, COLOR_MARKER, -1)
                cv2.putText(out, str(i), (p[0] + 6, p[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        return out

    def draw_bubble_grid(self, image: np.ndarray, centers_map: dict, radius: int = 10) -> np.ndarray:
        if image is None:
            return np.zeros((100, 100, 3), dtype=np.uint8)
        out = image.copy()
        if len(out.shape) == 2:
            out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
        for _, centers in (centers_map or {}).items():
            for cx, cy in centers:
                cv2.circle(out, (int(cx), int(cy)), max(2, int(radius)), (255, 0, 255), 1)
        return out

    def image_to_bytes(self, image: np.ndarray, format: str = "PNG") -> bytes:
        if image is None:
            return b""
        ok, buf = cv2.imencode(f".{format.lower()}", image)
        return buf.tobytes() if ok else b""
