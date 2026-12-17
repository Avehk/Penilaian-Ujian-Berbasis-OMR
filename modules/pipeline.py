"""
Main OMR processing pipeline. Orchestrates all modules.
Robust to small photos, uneven lighting, faint pencil marks, and answer anomalies.
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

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
        """Normalize shadows on warped A4 sheet without eroding filled bubbles."""
        h, w = gray.shape[:2]
        small_w = max(32, w // 4)
        small_h = max(32, h // 4)
        small = cv2.resize(gray, (small_w, small_h), interpolation=cv2.INTER_AREA)
        bg_small = cv2.medianBlur(small, 31)
        bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        bg = np.clip(bg, 1, 255)
        norm = cv2.divide(gray, bg, scale=255)
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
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
            return self._apply_M(img, M, w, h)
        except Exception:
            return None

    def _calibrate_from_markers(
        self, corners: np.ndarray, layout, marker_size: Optional[float] = None
    ) -> Optional[np.ndarray]:
        """
        Refine paper->canonical mapping using known marker RECT positions.
        detection corners = marker centers (tl,tr,br,bl).
        layout.registration_markers = marker rect origins (bl, br, tl, tr) in PDF coords bottom-left.
        """
        try:
            src = corners.astype(np.float32)
            if src.shape != (4, 2):
                return None
            ms = float(marker_size if marker_size is not None else getattr(layout, "marker_size", 30.0))
            from modules.perspective_correction import PerspectiveCorrector
            W, H = PerspectiveCorrector.TARGET_WIDTH, PerspectiveCorrector.TARGET_HEIGHT
            PDF_W, PDF_H = 595.27, 841.89
            sx, sy = W / PDF_W, H / PDF_H

            def pdf_marker_center(rect_xy):
                x, y = rect_xy  # bottom-left of rect in PDF coords
                cx = x + ms / 2.0
                cy = y + ms / 2.0
                ix = cx * sx
                iy = (PDF_H - cy) * sy
                return [ix, iy]

            m = layout.registration_markers
            if not m or len(m) != 4:
                return None
            bl_c = pdf_marker_center(m[0])
            br_c = pdf_marker_center(m[1])
            tl_c = pdf_marker_center(m[2])
            tr_c = pdf_marker_center(m[3])
            dst = np.array([tl_c, tr_c, br_c, bl_c], dtype=np.float32)
            M = cv2.getPerspectiveTransform(src, dst)
            if abs(float(np.linalg.det(M))) < 1e-8:
                return None
            return M
        except Exception:
            return None

    @staticmethod
    def _allowed_shifts(corners: np.ndarray) -> Tuple[int, ...]:
        """Prevent 90°/270° stretching by restricting shifts to portrait-preserving orientations."""
        pts = np.asarray(corners, dtype=np.float32).reshape(4, 2)
        avg_w = 0.5 * (
            float(np.linalg.norm(pts[1] - pts[0])) + float(np.linalg.norm(pts[2] - pts[3]))
        )
        avg_h = 0.5 * (
            float(np.linalg.norm(pts[3] - pts[0])) + float(np.linalg.norm(pts[2] - pts[1]))
        )
        if avg_h >= avg_w * 1.05:
            return (0, 2)  # portrait: hanya cek tegak (0°) dan terbalik (180°)
        if avg_w >= avg_h * 1.05:
            return (1, 3)  # landscape: putar ke potret (90° atau 270°)
        return (0, 2, 1, 3)

    def _best_marker_mapping(self, corners: np.ndarray, layout, warp_src: np.ndarray, w: int, h: int):
        """Pick the marker ordering (0° vs 180°) whose layout reads most confidently."""
        best_M, best_shift, best_score = None, 0, -1e9
        for shift in self._allowed_shifts(corners):
            M = self._calibrate_from_markers(np.roll(corners, shift, axis=0), layout)
            if M is None:
                continue
            warped = self._apply_M(warp_src, M, w, h)
            if warped is None:
                continue
            score = self._score_warped_layout(warped, layout, w, h)
            if score > best_score:
                best_score, best_M, best_shift = score, M, shift
        return best_M, best_shift

    def _nim_score_for_warp(self, warped: np.ndarray, layout, w: int, h: int) -> float:
        """Higher when NIM digits are read cleanly; used to rank detections."""
        PDF_W, PDF_H = 595.27, 841.89
        sx, sy = w / PDF_W, h / PDF_H
        nim_r = max(4, int(round(float(getattr(layout, "nim_bubble_radius", 7.5)) * sx)))
        nim_centers = [
            [(int(px * sx), int((PDF_H - py) * sy))
             for px, py in layout.nim_bubble_coords.get(d, [])]
            for d in range(4)
        ]
        try:
            analysis = self._enhance_warped_gray(warped)
            reading = self.nim_reader.read_nim(analysis, nim_centers, radius=nim_r)
            valid = sum(1 for d in reading.digits if d.status == "valid")
            multiple = sum(1 for d in reading.digits if d.status == "multiple")
            return valid * 10.0 + float(reading.confidence) * 2.0 - multiple * 4.0
        except Exception:
            return 0.0

    def _score_warped_layout(self, warped: np.ndarray, layout, w: int, h: int) -> float:
        """Combine NIM readability and sampled question-grid sanity to reject misoriented/cropped warps."""
        PDF_W, PDF_H = 595.27, 841.89
        sx, sy = w / PDF_W, h / PDF_H
        nim_r = max(4, int(round(float(getattr(layout, "nim_bubble_radius", 7.5)) * sx)))
        ans_r = max(5, int(round(float(getattr(layout, "ans_bubble_radius", 9.0)) * sx)))

        try:
            analysis = self._enhance_warped_gray(warped)
        except Exception:
            return -1e6

        # 1. Skor pembacaan NIM
        nim_score = 0.0
        nim_centers = [
            [(int(px * sx), int((PDF_H - py) * sy))
             for px, py in layout.nim_bubble_coords.get(d, [])]
            for d in range(4)
        ]
        try:
            reading = self.nim_reader.read_nim(analysis, nim_centers, radius=nim_r)
            valid = sum(1 for d in reading.digits if d.status == "valid")
            multiple = sum(1 for d in reading.digits if d.status == "multiple")
            nim_score = valid * 8.0 + float(reading.confidence) * 3.0 - multiple * 5.0
        except Exception:
            nim_score = 0.0

        # 2. Cek kewajaran grid soal (sampling hingga 8 soal tersebar)
        q_score = 0.0
        try:
            q_keys = sorted(layout.question_bubble_coords.keys())
            if q_keys:
                step = max(1, len(q_keys) // 8)
                sample_qs = q_keys[::step][:8]
                answered = 0
                multi_or_unc = 0
                conf_sum = 0.0
                for qn in sample_qs:
                    pts = [
                        (int(px * sx), int((PDF_H - py) * sy))
                        for px, py in layout.question_bubble_coords[qn]
                    ]
                    qr = self.bubble_detector.analyze_question(
                        analysis, pts, self.template.option_labels, qn, radius=ans_r
                    )
                    if qr.status == "answered":
                        answered += 1
                        conf_sum += float(qr.confidence)
                    elif qr.status in ("multiple", "uncertain"):
                        multi_or_unc += 1
                q_score = answered * 2.5 + conf_sum * 1.5 - multi_or_unc * 4.5
        except Exception:
            q_score = 0.0

        return nim_score + q_score

    def _pick_detection(self, prep, layout, w: int, h: int):
        """Choose valid detection + portrait-preserving mapping with the highest layout score."""
        detector = self.paper_detector
        candidates = []

        # Jalur utama: hormati prioritas & validasi ketat PaperDetector
        primary = detector.detect(prep)
        if primary.success and primary.corners is not None:
            candidates.append((prep, primary))

        # Tambah kandidat pembanding bersih (tanpa melompati ke relaxed bila sudah ada kandidat)
        for fn_name in ("_detect_concentric_markers", "_detect_via_largest_contour"):
            fn = getattr(detector, fn_name, None)
            if fn is None:
                continue
            try:
                res = fn(prep)
            except Exception:
                continue
            if (
                res.success
                and res.corners is not None
                and detector._valid_quad(
                    res.corners,
                    prep.gray.shape,
                    strict=True,
                    is_marker_quad=(res.method == "registration_markers"),
                )
            ):
                candidates.append((prep, res))

        # Jika belum ada kandidat valid, coba rotasi 90°/180°/270°
        if not candidates:
            for k in (1, 2, 3):
                alt = self._rotated_prep(prep, k)
                try:
                    res = detector.detect(alt)
                except Exception:
                    continue
                if res.success and res.corners is not None:
                    candidates.append((alt, res))

        if not candidates:
            return None

        dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
        best = None
        best_score = -1e9

        for cand_prep, cand_det in candidates:
            # Gunakan gray bersih agar tidak terjadi double illumination normalization
            warp_src = cand_prep.gray
            img_h, img_w = warp_src.shape[:2]
            qarea = abs(float(cv2.contourArea(np.asarray(cand_det.corners, dtype=np.float32))))
            area_bonus = min(1.0, qarea / float(img_w * img_h)) * 3.0

            is_marker = getattr(cand_det, "method", "") == "registration_markers"
            conf = float(getattr(cand_det, "confidence", 0.0))
            # Prioritaskan 4 marker konsentris sejati yang terdeteksi presisi
            method_bonus = 10.0 if (is_marker and conf >= 0.9) else (3.0 if is_marker else 0.0)
            sizes = (getattr(layout, "marker_size", 30.0), 22.0) if is_marker else (None,)

            shifts = self._allowed_shifts(cand_det.corners)
            for shift in shifts:
                src = np.roll(cand_det.corners, shift, axis=0).astype(np.float32)
                for marker_size in sizes:
                    if is_marker:
                        M = self._calibrate_from_markers(src, layout, marker_size)
                    else:
                        try:
                            M = cv2.getPerspectiveTransform(src, dst)
                            if abs(float(np.linalg.det(M))) < 1e-8:
                                M = None
                        except Exception:
                            M = None
                    if M is None:
                        continue
                    warped = self._apply_M(warp_src, M, w, h)
                    if warped is None:
                        continue
                    score = (
                        self._score_warped_layout(warped, layout, w, h)
                        + method_bonus
                        + conf * 2.0
                        + area_bonus
                    )
                    if score > best_score:
                        best_score = score
                        best = (cand_prep, cand_det, M, shift)
        return best

    def _apply_M(self, img: np.ndarray, M: np.ndarray, w: int, h: int):
        try:
            border_val = (255, 255, 255) if img.ndim == 3 else 255
            return cv2.warpPerspective(
                img,
                M,
                (w, h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=border_val,
            )
        except Exception:
            return None

    def _refine_centers(
        self,
        analysis_img: np.ndarray,
        centers_map: Dict[int, List[Tuple[int, int]]],
        radius: int,
        max_shift: int = 4,
    ) -> Dict[int, List[Tuple[int, int]]]:
        """Refine center ONLY for genuinely filled bubbles; keep empty bubbles at exact calibrated centers."""
        if analysis_img is None:
            return centers_map
        h, w = analysis_img.shape[:2]
        max_shift = min(int(max_shift), 4)
        roi_size = radius * 2
        inner_r = max(2, int(radius * 0.6))
        mask = np.zeros((roi_size, roi_size), dtype=np.uint8)
        cv2.circle(mask, (radius, radius), inner_r, 255, -1)
        mask_bool = mask > 0

        refined = {}
        for qn, pts in centers_map.items():
            npts = []
            for (cx, cy) in pts:
                cx_i, cy_i = int(cx), int(cy)
                if cx_i < radius or cy_i < radius or cx_i >= w - radius or cy_i >= h - radius:
                    npts.append((cx_i, cy_i))
                    continue

                orig_roi = analysis_img[cy_i - radius:cy_i + radius, cx_i - radius:cx_i + radius]
                if orig_roi.shape != (roi_size, roi_size):
                    npts.append((cx_i, cy_i))
                    continue

                orig_vals = orig_roi[mask_bool]
                # Jika pusat asli terang (bulatan kosong), jangan geser ke garis tepi/header
                if float(np.percentile(orig_vals, 50)) > 205.0:
                    npts.append((cx_i, cy_i))
                    continue

                orig_s = 255.0 - float(np.percentile(orig_vals, 40))
                best = (cx_i, cy_i)
                best_s = orig_s

                for dy in range(-max_shift, max_shift + 1, 2):
                    for dx in range(-max_shift, max_shift + 1, 2):
                        if dx == 0 and dy == 0:
                            continue
                        nx, ny = cx_i + dx, cy_i + dy
                        if nx < radius or ny < radius or nx >= w - radius or ny >= h - radius:
                            continue
                        roi = analysis_img[ny - radius:ny + radius, nx - radius:nx + radius]
                        if roi.shape != (roi_size, roi_size):
                            continue
                        vals = roi[mask_bool]
                        # Pastikan minimal 65% inti benar-benar gelap (bukan sekadar menyentuh garis pinggir)
                        if float(np.percentile(vals, 65)) >= 185.0:
                            continue
                        s = 255.0 - float(np.percentile(vals, 40))
                        if s > best_s + 8.0:
                            best_s = s
                            best = (nx, ny)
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
            for w in quality.get('warnings', []):
                result.warnings.append(str(w))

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

            # Detect: evaluate valid candidates and pick the cleanest alignment.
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

            # Warp with the selected mapping (use clean gray to avoid double normalization)
            result.stage_reached = 'perspective_correction'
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
                if getattr(detection, "method", "") == "registration_markers":
                    result.warnings.append("Alignment: marker-calibrated.")
                else:
                    result.warnings.append("Alignment: paper-contour.")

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
            qmap = self._refine_centers(analysis_gray, qmap, ans_r, max_shift=max(4, ans_r // 3))
            result.bubble_centers_map = qmap

            nim_centers = []
            for d in range(4):
                pts = layout.nim_bubble_coords.get(d, [])
                nim_centers.append([(int(px * sx), int((PDF_H - py) * sy)) for px, py in pts])
            nim_ref = {d: pts for d, pts in enumerate(nim_centers)}
            nim_ref = self._refine_centers(analysis_gray, nim_ref, nim_r, max_shift=max(4, nim_r // 3))
            nim_centers = [nim_ref.get(d, nim_centers[d]) for d in range(4)]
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
                if not centers:
                    continue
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