"""
Main OMR processing pipeline. Orchestrates all modules.
Robust to small photos, uneven lighting, faint pencil marks, and answer anomalies.
"""
import cv2
import numpy as np
import math
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple
import logging

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    success: bool
    grading_result: Optional[object] = None
    nim_reading: Optional[object] = None
    original: Optional[np.ndarray] = None
    gray: Optional[np.ndarray] = None
    blurred: Optional[np.ndarray] = None
    edges: Optional[np.ndarray] = None
    contours_img: Optional[np.ndarray] = None
    paper_detected_img: Optional[np.ndarray] = None
    warped: Optional[np.ndarray] = None
    warped_color: Optional[np.ndarray] = None
    threshold_img: Optional[np.ndarray] = None
    bubble_grid_img: Optional[np.ndarray] = None
    annotated: Optional[np.ndarray] = None
    question_readings: List[object] = field(default_factory=list)
    bubble_centers_map: Dict[int, List[Tuple[int, int]]] = field(default_factory=dict)
    nim_bubble_centers: List[List[Tuple[int, int]]] = field(default_factory=list)
    error_message: str = ''
    warnings: List[str] = field(default_factory=list)
    stage_reached: str = ''


class OMRPipeline:
    def __init__(self, template, fill_threshold: Optional[float] = None, dpi: int = 150):
        self.template = template
        self.fill_threshold = fill_threshold
        self.dpi = dpi
        self._init_modules()

    def _init_modules(self):
        from modules.image_preprocessing import ImagePreprocessor
        from modules.paper_detection import PaperDetector
        from modules.perspective_correction import PerspectiveCorrector
        from modules.bubble_detection import BubbleDetector
        from modules.nim_reader import NIMReader
        from modules.grading import Grader
        from modules.visualization import Visualizer

        self.preprocessor = ImagePreprocessor()
        self.paper_detector = PaperDetector()
        self.perspective_corrector = PerspectiveCorrector()
        self.bubble_detector = BubbleDetector(fill_threshold=self.fill_threshold)
        self.nim_reader = NIMReader(detector=self.bubble_detector)
        self.grader = Grader()
        self.visualizer = Visualizer()

    @staticmethod
    def _rotated_prep(prep, k: int):
        """Rotate every preprocessing image by k * 90 degrees (CCW)."""
        from modules.image_preprocessing import PreprocessingResult

        def rot(arr):
            return np.rot90(arr, k).copy() if arr is not None else None

        inter = {
            key: rot(value)
            for key, value in (prep.intermediate_images or {}).items()
            if value is not None
        }
        return PreprocessingResult(
            original=rot(prep.original),
            gray=rot(prep.gray),
            blurred=rot(prep.blurred),
            edges=rot(prep.edges),
            threshold=rot(prep.threshold),
            intermediate_images=inter,
            enhanced_gray=rot(prep.enhanced_gray),
        )

    def _enhance_warped_gray(self, gray: np.ndarray) -> np.ndarray:
        bg = cv2.medianBlur(gray, 31)
        bg = np.clip(bg, 1, 255)
        norm = cv2.divide(gray, bg, scale=255)
        clahe = cv2.createCLAHE(clipLimit=2.8, tileGridSize=(8, 8))
        enh = clahe.apply(norm)
        return cv2.bilateralFilter(enh, 5, 35, 35)

    def _bubble_binary(self, warped_gray: np.ndarray) -> np.ndarray:
        enh = self._enhance_warped_gray(warped_gray)
        blur = cv2.GaussianBlur(enh, (3, 3), 0)
        _, o = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        a = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 7)
        th = cv2.bitwise_or(o, a)
        th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8), 1)
        return th

    def _warp_quad(self, img: np.ndarray, corners: np.ndarray, w: int, h: int) -> Optional[np.ndarray]:
        try:
            dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
            M = cv2.getPerspectiveTransform(corners.astype(np.float32), dst)
            return cv2.warpPerspective(img, M, (w, h))
        except Exception:
            return None

    def _calibrate_from_markers(self, corners: np.ndarray, layout, marker_size: Optional[float] = None) -> Optional[np.ndarray]:
        """
        Refine paper->canonical mapping using known marker RECT positions.
        detection corners = marker centers (tl,tr,br,bl).
        layout.registration_markers = marker rect origins (bl, br, tl, tr) in PDF coords bottom-left.
        """
        try:
            # source: detected marker centers in order tl,tr,br,bl
            src = corners.astype(np.float32)
            if src.shape != (4, 2):
                return None
            ms = float(marker_size if marker_size is not None else getattr(layout, "marker_size", 22.0))
            mi = float(getattr(layout, "marker_inset", 18.0))
            # destination marker centers in CANONICAL image coords (origin top-left, A4 target)
            # Use same canonical as PerspectiveCorrector
            from modules.perspective_correction import PerspectiveCorrector
            W, H = PerspectiveCorrector.TARGET_WIDTH, PerspectiveCorrector.TARGET_HEIGHT
            PDF_W, PDF_H = 595.27, 841.89
            sx, sy = W / PDF_W, H / PDF_H
            def pdf_marker_center(rect_xy):
                x, y = rect_xy  # bottom-left of rect in PDF coords
                cx = x + ms / 2.0
                cy = y + ms / 2.0
                # to image coords (top-left origin)
                ix = cx * sx
                iy = (PDF_H - cy) * sy
                return [ix, iy]
            # layout order stored as [bl, br, tl, tr]
            m = layout.registration_markers
            if not m or len(m) != 4:
                return None
            bl_c = pdf_marker_center(m[0]); br_c = pdf_marker_center(m[1])
            tl_c = pdf_marker_center(m[2]); tr_c = pdf_marker_center(m[3])
            dst = np.array([tl_c, tr_c, br_c, bl_c], dtype=np.float32)
            M = cv2.getPerspectiveTransform(src, dst)
            return M
        except Exception:
            return None

    def _anchor_present_for_warp(self, warped: np.ndarray, layout, w: int, h: int) -> bool:
        """True when the asymmetric top-left 'ATAS' anchor is visible in the warped page.

        The 4 corner markers are symmetric, so a 90/180-degree rotated capture can be
        mapped to the canonical page and swap the NIM area with the answer area. The
        printed anchor exists only at the top-left of the sheet, which makes the
        correct orientation unambiguous for sheets generated with the new layout.
        Older sheets without the anchor keep the legacy NIM-based ranking.
        """
        anchor = getattr(layout, "orientation_anchor", None)
        if warped is None or not anchor:
            return False
        try:
            PDF_W, PDF_H = 595.27, 841.89
            sx, sy = w / PDF_W, h / PDF_H
            ax, ay, aw, ah = [float(v) for v in anchor]
            x0 = int(max(0, round(ax * sx)))
            x1 = int(min(w, round((ax + aw) * sx)))
            y0 = int(max(0, round((PDF_H - (ay + ah)) * sy)))
            y1 = int(min(h, round((PDF_H - ay) * sy)))
            if (x1 - x0) < 4 or (y1 - y0) < 2:
                return False
            roi = warped[y0:y1, x0:x1]
            if roi.size == 0:
                return False
            if roi.ndim == 3:
                roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            # The anchor tab is mostly solid black; a blank or swapped region is not.
            dark_ratio = float(np.mean(roi < 160))
            return dark_ratio >= 0.20
        except Exception:
            return False

    def _best_marker_mapping(self, corners: np.ndarray, layout, warp_src: np.ndarray, w: int, h: int):
        """Pick the marker ordering that keeps the anchor upright and NIM readable."""
        best_M, best_shift, best_score = None, 0, -1.0
        PDF_W, PDF_H = 595.27, 841.89
        sx, sy = w / PDF_W, h / PDF_H
        nim_r = max(4, int(round(float(getattr(layout, "nim_bubble_radius", 7.5)) * sx)))
        nim_digits = len(layout.nim_bubble_coords)
        nim_centers = [
            [(int(px * sx), int((PDF_H - py) * sy))
             for px, py in layout.nim_bubble_coords.get(d, [])]
            for d in range(nim_digits)
        ]
        for shift in range(4):
            M = self._calibrate_from_markers(np.roll(corners, shift, axis=0), layout)
            if M is None:
                continue
            warped = self._apply_M(warp_src, M, w, h)
            if warped is None:
                continue
            anchor_bonus = 100.0 if self._anchor_present_for_warp(warped, layout, w, h) else 0.0
            try:
                analysis = self._enhance_warped_gray(warped)
                reading = self.nim_reader.read_nim(analysis, nim_centers, radius=nim_r)
                valid = sum(1 for d in reading.digits if d.status == "valid")
                score = anchor_bonus + valid * 10.0 + float(reading.confidence)
            except Exception:
                score = anchor_bonus
            if score > best_score:
                best_score, best_M, best_shift = score, M, shift
        return best_M, best_shift

    def _nim_score_for_warp(self, warped: np.ndarray, layout, w: int, h: int) -> float:
        """Higher when NIM digits are read cleanly; used to rank detections."""
        PDF_W, PDF_H = 595.27, 841.89
        sx, sy = w / PDF_W, h / PDF_H
        nim_r = max(4, int(round(float(getattr(layout, "nim_bubble_radius", 7.5)) * sx)))
        nim_digits = len(layout.nim_bubble_coords)
        nim_centers = [
            [(int(px * sx), int((PDF_H - py) * sy))
             for px, py in layout.nim_bubble_coords.get(d, [])]
            for d in range(nim_digits)
        ]
        try:
            analysis = self._enhance_warped_gray(warped)
            reading = self.nim_reader.read_nim(analysis, nim_centers, radius=nim_r)
            valid = sum(1 for d in reading.digits if d.status == "valid")
            return valid * 10.0 + float(reading.confidence)
        except Exception:
            return 0.0

    def _pick_detection(self, prep, layout, w: int, h: int):
        """Choose detection + mapping with the most readable NIM."""
        detector = self.paper_detector
        candidates = []
        detectors = (
            detector.detect,
            detector._detect_via_registration_markers,
            detector._detect_via_largest_contour,
            detector._detect_via_largest_contour_relaxed,
        )
        for fn in detectors:
            try:
                res = fn(prep)
            except Exception:
                continue
            if res.success and res.corners is not None:
                candidates.append((prep, res, 0))
        for k in (3, 1, 2):
            alt = self._rotated_prep(prep, k)
            try:
                res = detector.detect(alt)
            except Exception:
                continue
            if res.success and res.corners is not None:
                candidates.append((alt, res, k))

        dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
        best = None
        best_score = -1.0
        for cand_prep, cand_det, rot_k in candidates:
            warp_src = getattr(cand_prep, "enhanced_gray", None)
            if warp_src is None:
                warp_src = cand_prep.gray
            qarea = abs(float(cv2.contourArea(np.asarray(cand_det.corners, dtype=np.float32))))
            area_bonus = min(1.0, qarea / float(w * h)) * 0.2
            is_marker = getattr(cand_det, "method", "") == "registration_markers"
            sizes = (getattr(layout, "marker_size", 30.0), 22.0) if is_marker else (None,)
            for shift in range(4):
                src = np.roll(cand_det.corners, shift, axis=0).astype(np.float32)
                for marker_size in sizes:
                    if is_marker:
                        M = self._calibrate_from_markers(src, layout, marker_size)
                    else:
                        try:
                            M = cv2.getPerspectiveTransform(src, dst)
                        except Exception:
                            M = None
                    if M is None:
                        continue
                    warped = self._apply_M(warp_src, M, w, h)
                    if warped is None:
                        continue
                    anchor_bonus = 100.0 if self._anchor_present_for_warp(warped, layout, w, h) else 0.0
                    score = (
                        anchor_bonus
                        + self._nim_score_for_warp(warped, layout, w, h)
                        + float(getattr(cand_det, "confidence", 0.0)) * 0.5
                        + area_bonus
                        - (2.0 if rot_k else 0.0)  # prefer the unrotated capture on near-ties
                    )
                    if score > best_score:
                        best_score = score
                        best = (cand_prep, cand_det, M, shift, rot_k)
        return best

    @staticmethod
    def _mapping_rotation_deg(M: Optional[np.ndarray]) -> int:
        """Nearest 90-degree rotation of the linear part of a 2x3 warp matrix."""
        if M is None:
            return 0
        try:
            a, b = float(M[0, 0]), float(M[0, 1])
            c, d = float(M[1, 0]), float(M[1, 1])
            # Prefer the dominant axis so slight perspective skew stays harmless.
            if abs(a) + abs(d) >= abs(b) + abs(c):
                ang = math.degrees(math.atan2(c, a)) if abs(a) >= 1e-9 else (90.0 if c > 0 else -90.0)
            else:
                ang = math.degrees(math.atan2(-b, d)) if abs(d) >= 1e-9 else (90.0 if b < 0 else -90.0)
            return int(round(ang / 90.0) * 90) % 360
        except Exception:
            return 0

    @staticmethod
    def _net_orientation_correction(rot_k: int, M: Optional[np.ndarray]) -> int:
        """Total CCW rotation applied to the original capture (0/90/180/270)."""
        return int((int(rot_k) * 90 + OMRPipeline._mapping_rotation_deg(M)) % 360)

    def _apply_M(self, img: np.ndarray, M: np.ndarray, w: int, h: int):
        try:
            return cv2.warpPerspective(img, M, (w, h))
        except Exception:
            return None

    def _refine_centers(self, analysis_img: np.ndarray, centers_map: Dict[int, List[Tuple[int, int]]],
                        radius: int, max_shift: int = 6) -> Dict[int, List[Tuple[int, int]]]:
        """Small local search around expected centers to tolerate minor misalignment."""
        if analysis_img is None:
            return centers_map
        h, w = analysis_img.shape[:2]
        refined = {}
        # score function prefers darker mark (for grayscale) / higher ink (binary-like)
        for qn, pts in centers_map.items():
            npts = []
            for (cx, cy) in pts:
                best = (cx, cy); best_s = -1e9
                for dy in range(-max_shift, max_shift + 1, 2):
                    for dx in range(-max_shift, max_shift + 1, 2):
                        nx, ny = int(cx + dx), int(cy + dy)
                        if nx < radius or ny < radius or nx >= w - radius or ny >= h - radius:
                            continue
                        x1, y1, x2, y2 = nx - radius, ny - radius, nx + radius, ny + radius
                        roi = analysis_img[y1:y2, x1:x2]
                        if roi.size == 0: continue
                        mask = np.zeros(roi.shape[:2], dtype=np.uint8)
                        cv2.circle(mask, (roi.shape[1]//2, roi.shape[0]//2), max(2, int(radius*0.6)), 255, -1)
                        vals = roi[mask>0]
                        if vals.size == 0: continue
                        if float(np.std(vals)) < 2 and (np.max(vals)-np.min(vals)) < 3:
                            # binary-like but use mean
                            s = float(np.mean(vals))
                        else:
                            # grayscale: darker = higher score (invert)
                            s = 255.0 - float(np.percentile(vals, 40))
                        if s > best_s:
                            best_s = s; best = (nx, ny)
                npts.append(best)
            refined[qn] = npts
        return refined

    def process(self, image_source, full_visualization: bool = False) -> PipelineResult:
        result = PipelineResult(success=False)
        try:
            # Load
            result.stage_reached = 'loading'
            img = self.preprocessor.load_image(image_source)
            if img is None:
                result.error_message = 'Gagal memuat gambar. Pastikan file JPG/PNG valid.'
                return result
            quality = self.preprocessor.check_image_quality(img)
            for w in quality.get('warnings', []): result.warnings.append(str(w))

            # Preprocess
            result.stage_reached = 'preprocessing'
            prep = self.preprocessor.preprocess(img)
            result.original = prep.original
            result.gray = prep.gray
            result.blurred = prep.blurred
            result.edges = prep.edges
            if full_visualization:
                try:
                    contours, _ = cv2.findContours(prep.edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
                    result.contours_img = self.visualizer.draw_contours_debug(prep.original, contours)
                except Exception as e:
                    result.warnings.append(f"Viz contours: {e}")

            # Layout (needed for calibration and candidate scoring)
            from modules.pdf_generator import PDFGenerator
            layout = PDFGenerator().get_layout_config(self.template)
            from modules.perspective_correction import PerspectiveCorrector
            TW, TH = PerspectiveCorrector.TARGET_WIDTH, PerspectiveCorrector.TARGET_HEIGHT

            # Detect: evaluate several candidates and keep the one whose NIM reads best.
            result.stage_reached = 'paper_detection'
            chosen = self._pick_detection(prep, layout, TW, TH)
            if chosen is None:
                result.error_message = (
                    "Marker sudut tidak terdeteksi setelah beberapa percobaan. "
                    "Coba foto lebih tegak, terang, dan pastikan keempat marker terlihat."
                )
                return result
            prep, detection, M, shift, rot_k = chosen
            net_rot = self._net_orientation_correction(rot_k, M)
            if net_rot:
                result.warnings.append(f"Orientasi halaman dikoreksi otomatis ({net_rot}°).")
            result.original = prep.original
            result.gray = prep.gray
            result.blurred = prep.blurred
            result.edges = prep.edges
            if full_visualization:
                try:
                    contours, _ = cv2.findContours(prep.edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
                    result.contours_img = self.visualizer.draw_contours_debug(prep.original, contours)
                except Exception as e:
                    result.warnings.append(f"Viz contours: {e}")
                try:
                    result.paper_detected_img = self.visualizer.draw_paper_corners(prep.original, detection.corners)
                except Exception as e:
                    result.warnings.append(f"Viz marker: {e}")

            # Warp with the selected mapping
            result.stage_reached = 'perspective_correction'
            warp_src = getattr(prep, "enhanced_gray", None)
            if warp_src is None:
                warp_src = prep.gray
            if M is not None:
                warped = self._apply_M(warp_src, M, TW, TH)
                warped_color = self._apply_M(prep.original, M, TW, TH)
                out_size = (TW, TH)
                if warped is None:
                    M = None
            if M is None:
                warp_result = self.perspective_corrector.correct(warp_src, detection.corners)
                if not warp_result.success or warp_result.warped is None:
                    result.error_message = f'Koreksi perspektif gagal: {warp_result.error_message}'
                    return result
                warped = warp_result.warped
                try:
                    color_warp = self.perspective_corrector.correct_color(prep.original, detection.corners)
                    warped_color = color_warp.warped if getattr(color_warp, "success", False) else None
                except Exception:
                    warped_color = None
                out_size = warp_result.output_size
            else:
                result.warnings.append("Alignment: marker-calibrated.")

            result.warped = warped
            result.warped_color = warped_color

            # Analysis image: enhanced grayscale (better for ticks/faint) + binary for reference
            result.stage_reached = 'thresholding'
            analysis_gray = self._enhance_warped_gray(warped)
            thresh = self._bubble_binary(warped)
            result.threshold_img = thresh

            # Coordinate mapping
            result.stage_reached = 'bubble_mapping'
            PDF_W, PDF_H = 595.27, 841.89
            w_img, h_img = out_size
            sx, sy = w_img / PDF_W, h_img / PDF_H
            ans_r = max(5, int(round(getattr(layout, "ans_bubble_radius", 9.0) * sx)))
            nim_r = max(4, int(round(getattr(layout, "nim_bubble_radius", 7.5) * sx)))

            qmap = {}
            for qn, pts in layout.question_bubble_coords.items():
                qmap[qn] = [(int(px * sx), int((PDF_H - py) * sy)) for px, py in pts]
            # local refinement to tolerate layout/warp drift
            qmap = self._refine_centers(analysis_gray, qmap, ans_r, max_shift=max(4, ans_r // 3))
            result.bubble_centers_map = qmap

            nim_centers = []
            nim_digits = len(layout.nim_bubble_coords)
            for d in range(nim_digits):
                pts = layout.nim_bubble_coords.get(d, [])
                nim_centers.append([(int(px * sx), int((PDF_H - py) * sy)) for px, py in pts])
            # refine NIM
            nim_ref = {}
            for d, pts in enumerate(nim_centers): nim_ref[d] = pts
            nim_ref = self._refine_centers(analysis_gray, nim_ref, nim_r, max_shift=max(4, nim_r // 3))
            nim_centers = [nim_ref.get(d, nim_centers[d]) for d in range(nim_digits)]
            result.nim_bubble_centers = nim_centers

            if full_visualization:
                try:
                    grid_base = result.warped_color if result.warped_color is not None else result.warped
                    result.bubble_grid_img = self.visualizer.draw_bubble_grid(grid_base, qmap, radius=ans_r)
                except Exception as e:
                    result.warnings.append(f"Viz grid: {e}")

            # NIM (auto) - use grayscale analysis image
            result.stage_reached = 'nim_recognition'
            nim_reading = self.nim_reader.read_nim(analysis_gray, nim_centers, radius=nim_r)
            result.nim_reading = nim_reading
            if nim_reading and getattr(nim_reading, "has_ambiguous", False):
                result.warnings.append("NIM ambigu/kosong (tidak ditebak). Periksa manual.")

            # Answers (auto)
            result.stage_reached = 'answer_recognition'
            q_readings = []
            for qn in range(1, int(self.template.num_questions) + 1):
                centers = qmap.get(qn)
                if not centers: continue
                q_readings.append(self.bubble_detector.analyze_question(
                    analysis_gray, centers, self.template.option_labels, qn, radius=ans_r
                ))
            result.question_readings = q_readings

            # Grade
            result.stage_reached = 'grading'
            grading = self.grader.grade(self.template, q_readings, nim_reading)
            result.grading_result = grading
            flagged = (getattr(grading, "multiple", 0) or 0) + (getattr(grading, "uncertain", 0) or 0)
            if flagged:
                result.warnings.append(f"{flagged} jawaban ganda/ragu (tidak ditebak) — tinjau manual.")

            # Annotate
            result.stage_reached = 'annotation'
            try:
                ann_base = result.warped_color if result.warped_color is not None else result.warped
                if ann_base is not None:
                    regions = []
                    def _img_box(rect):
                        rx, ry, rw, rh = [float(v) for v in rect]
                        return (
                            int(round(rx * sx)), int(round((PDF_H - (ry + rh)) * sy)),
                            int(round((rx + rw) * sx)), int(round((PDF_H - ry) * sy)),
                        )
                    if getattr(layout, "nim_region", None):
                        regions.append((_img_box(layout.nim_region), "AREA NIM", (255, 110, 30)))
                    if getattr(layout, "answer_region", None):
                        regions.append((_img_box(layout.answer_region), "AREA JAWABAN", (60, 170, 60)))
                    result.annotated = self.visualizer.annotate_answer_sheet(
                        ann_base, grading.question_results, qmap, radius=ans_r,
                        option_labels=self.template.option_labels, regions=regions,
                    )
            except Exception as e:
                result.warnings.append(f"Viz anotasi: {e}")

            result.success = True
            result.stage_reached = 'complete'
        except Exception as e:
            logger.exception("Pipeline error at %s", result.stage_reached)
            result.error_message = f"Kesalahan tahap {result.stage_reached}: {e}"
            if full_visualization:
                result.warnings.append("Gunakan Visualisasi Lengkap untuk debug tahap yang gagal.")
        return result
