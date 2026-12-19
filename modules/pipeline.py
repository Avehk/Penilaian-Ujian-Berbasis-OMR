"""
Main OMR processing pipeline. Orchestrates all modules.
Robust to small photos, uneven lighting, faint pencil marks, and answer anomalies.
"""
import cv2
import numpy as np
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict, Tuple
import logging

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    success: bool
    grading_result: Optional[object] = None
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
        from modules.grading import Grader
        from modules.visualization import Visualizer

        self.preprocessor = ImagePreprocessor()
        self.paper_detector = PaperDetector()
        self.perspective_corrector = PerspectiveCorrector()
        self.bubble_detector = BubbleDetector(fill_threshold=self.fill_threshold)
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

    def _enhance_warped_gray(self, gray: np.ndarray, large_shadow: bool = False) -> np.ndarray:
        if large_shadow:
            # A broad shadow is not removed by a 31px median background, which
            # follows the shadow instead of estimating the paper underneath.
            bg = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(41.0, gray.shape[1] / 60.0))
        else:
            bg = cv2.medianBlur(gray, 31)
        bg = np.clip(bg, 1, 255)
        norm = cv2.divide(gray, bg, scale=255)
        clahe = cv2.createCLAHE(clipLimit=2.8, tileGridSize=(8, 8))
        enh = clahe.apply(norm)
        return cv2.bilateralFilter(enh, 5, 35, 35)

    @staticmethod
    def _has_large_shadow(gray: np.ndarray) -> bool:
        h = gray.shape[0]
        if h < 300:
            return False
        top = float(np.mean(gray[:h // 3]))
        bottom = float(np.mean(gray[2 * h // 3:]))
        return abs(top - bottom) > 35.0

    def _bubble_binary(self, warped_gray: np.ndarray, large_shadow: bool = False) -> np.ndarray:
        enh = self._enhance_warped_gray(warped_gray, large_shadow=large_shadow)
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
            ms = float(marker_size if marker_size is not None else getattr(layout, "marker_size", 30.0))
            mi = float(getattr(layout, "marker_inset", 16.0))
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

    def _bubble_grid_score_for_warp(self, warped: np.ndarray, layout, w: int, h: int) -> float:
        """Score a candidate warp by how well printed answer rings line up.

        The full grid of printed bubble outlines is used to rank marker
        orderings: a correct mapping puts a dark ring at every expected centre,
        while a rotated/flipped mapping does not.
        """
        if warped is None:
            return 0.0
        try:
            analysis = self._enhance_warped_gray(warped)
            PDF_W, PDF_H = 595.27, 841.89
            sx, sy = w / PDF_W, h / PDF_H
            r = max(4, int(round(float(getattr(layout, "ans_bubble_radius", 9.0)) * sx)))
            qs = sorted(layout.question_bubble_coords)
            if not qs:
                return 0.0
            step = max(1, len(qs) // 12)
            pts = []
            for qn in qs[::step][:12]:
                for px, py in layout.question_bubble_coords[qn][:3]:
                    pts.append((int(px * sx), int((PDF_H - py) * sy)))
            if not pts:
                return 0.0
            yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
            dist = np.sqrt(xx * xx + yy * yy)
            mask = (dist >= r - 2) & (dist <= r + 2)
            scores = []
            for cx, cy in pts:
                if cx < r or cy < r or cx >= w - r or cy >= h - r:
                    continue
                patch = analysis[cy - r:cy + r + 1, cx - r:cx + r + 1]
                if patch.shape != mask.shape or not patch.size:
                    continue
                scores.append(255.0 - float(np.mean(patch[mask])))
            return float(np.mean(scores)) if scores else 0.0
        except Exception:
            return 0.0

    def _pick_detection(self, prep, layout, w: int, h: int):
        """Choose the detection + marker ordering that best aligns the answer grid."""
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
                candidates.append((prep, res))
        for k in (3, 1, 2):
            alt = self._rotated_prep(prep, k)
            try:
                res = detector.detect(alt)
            except Exception:
                continue
            if res.success and res.corners is not None:
                candidates.append((alt, res))

        dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
        best = None
        best_score = -1.0
        for cand_prep, cand_det in candidates:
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
                    score = (
                        self._bubble_grid_score_for_warp(warped, layout, w, h)
                        + float(getattr(cand_det, "confidence", 0.0)) * 0.5
                        + area_bonus
                        # A marker quad is normally ordered TL, TR, BR, BL.
                        # Only accept a rotated order when the evidence is
                        # clearly stronger; the rotated-prep candidates above
                        # already handle sheets photographed sideways.
                        - (0.0 if shift == 0 else 2.0)
                    )
                    if score > best_score:
                        best_score = score
                        best = (cand_prep, cand_det, M, shift)
        return best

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

    def _refine_grid_alignment(
        self,
        analysis_img: np.ndarray,
        centers_map: Dict[int, List[Tuple[int, int]]],
        radius: int,
        max_shift: int,
    ) -> Dict[int, List[Tuple[int, int]]]:
        """Fit one small global correction to all expected bubble centres.

        Used only for skewed photos.  A coarse per-centre search is turned
        into an affine correction when enough centres agree, then a short
        local refinement is applied again.  Straight photos keep the original
        per-centre refinement so their calibrated accuracy is unchanged.
        """
        coarse = self._refine_centers(analysis_img, centers_map, radius, max_shift)
        src, dst = [], []
        for qn, pts in centers_map.items():
            for (ox, oy), (nx, ny) in zip(pts, coarse.get(qn, [])):
                if abs(nx - ox) <= max_shift and abs(ny - oy) <= max_shift:
                    src.append([ox, oy])
                    dst.append([nx, ny])
        if len(src) >= 12:
            try:
                M, inliers = cv2.estimateAffinePartial2D(
                    np.float32(src), np.float32(dst),
                    method=cv2.RANSAC,
                    ransacReprojThreshold=max(2.0, radius * 0.25),
                )
                if M is not None and inliers is not None:
                    good = int(inliers.sum())
                    if good >= max(8, int(0.6 * len(src))):
                        aligned = {}
                        for qn, pts in centers_map.items():
                            arr = np.float32(pts).reshape(-1, 1, 2)
                            mapped = cv2.transform(arr, M).reshape(-1, 2)
                            aligned[qn] = [
                                (int(round(x)), int(round(y))) for x, y in mapped
                            ]
                        return self._refine_centers(
                            analysis_img, aligned, radius,
                            max_shift=max(3, radius // 3),
                        )
            except Exception:
                pass
        return coarse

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

            # Detect: evaluate several candidates and keep the one whose answer grid aligns best.
            result.stage_reached = 'paper_detection'
            chosen = self._pick_detection(prep, layout, TW, TH)
            if chosen is None:
                result.error_message = (
                    "Marker sudut tidak terdeteksi setelah beberapa percobaan. "
                    "Coba foto lebih tegak, terang, dan pastikan keempat marker terlihat."
                )
                return result
            prep, detection, M, shift = chosen
            if shift:
                result.warnings.append(f"Orientasi halaman dikoreksi otomatis ({shift * 90}°).")
            from modules.paper_detection import PaperDetector
            skew_info = PaperDetector.analyze_skew(detection.corners)
            if skew_info["level"] == "moderate":
                result.warnings.append(
                    f"Foto agak miring (deviasi {skew_info['deviation']:.0f}°); hasil mungkin kurang akurat."
                )
            elif skew_info["level"] == "severe":
                result.warnings.append(
                    f"Foto terlalu miring dari samping (deviasi {skew_info['deviation']:.0f}°). "
                    "Ambil ulang dari atas bila memungkinkan."
                )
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
            shadow_fix = self._has_large_shadow(warped)
            if shadow_fix:
                result.warnings.append("Bayangan besar terdeteksi; koreksi cahaya diperkuat.")
            analysis_gray = self._enhance_warped_gray(warped, large_shadow=shadow_fix)
            thresh = self._bubble_binary(warped, large_shadow=shadow_fix)
            result.threshold_img = thresh

            # Coordinate mapping
            result.stage_reached = 'bubble_mapping'
            PDF_W, PDF_H = 595.27, 841.89
            w_img, h_img = out_size
            sx, sy = w_img / PDF_W, h_img / PDF_H
            ans_r = max(5, int(round(getattr(layout, "ans_bubble_radius", 9.0) * sx)))

            qmap = {}
            for qn, pts in layout.question_bubble_coords.items():
                qmap[qn] = [(int(px * sx), int((PDF_H - py) * sy)) for px, py in pts]
            # Straight photos keep the calibrated local refinement.  Skewed
            # photos first get one global affine correction fitted from the
            # agreed local shifts, which fixes drift that grows toward the
            # far edge of a strongly perspective sheet.
            if skew_info["level"] == "normal":
                qmap = self._refine_centers(
                    analysis_gray, qmap, ans_r, max_shift=max(4, ans_r // 3)
                )
            else:
                qmap = self._refine_grid_alignment(
                    analysis_gray, qmap, ans_r, max_shift=max(10, ans_r)
                )
                result.warnings.append("Pemetaan grid disesuaikan karena foto miring.")
            result.bubble_centers_map = qmap

            if full_visualization:
                try:
                    grid_base = result.warped_color if result.warped_color is not None else result.warped
                    result.bubble_grid_img = self.visualizer.draw_bubble_grid(grid_base, qmap, radius=ans_r)
                except Exception as e:
                    result.warnings.append(f"Viz grid: {e}")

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
            source = str(image_source) if isinstance(image_source, (str, Path)) else ''
            grading = self.grader.grade(self.template, q_readings, source_image=source)
            result.grading_result = grading
            flagged = (getattr(grading, "multiple", 0) or 0) + (getattr(grading, "uncertain", 0) or 0)
            if flagged:
                result.warnings.append(f"{flagged} jawaban ganda/ragu (tidak ditebak) — tinjau manual.")

            # Annotate
            result.stage_reached = 'annotation'
            try:
                ann_base = result.warped_color if result.warped_color is not None else result.warped
                if ann_base is not None:
                    result.annotated = self.visualizer.annotate_answer_sheet(
                        ann_base, grading.question_results, qmap, radius=ans_r, option_labels=self.template.option_labels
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
