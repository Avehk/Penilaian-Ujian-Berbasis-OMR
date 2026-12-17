"""
Paper and registration marker detection module.
Detects answer sheet boundaries and registration markers using OpenCV.
Robust to phone photos, small images (after upscale), and imperfect lighting.
"""
from itertools import combinations
import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class DetectionResult:
    success: bool
    corners: Optional[np.ndarray] = None  # 4 corners of paper (tl, tr, br, bl)
    registration_markers: List[Tuple] = field(default_factory=list)
    confidence: float = 0.0
    method: str = ""
    error_message: str = ""
    debug_images: dict = field(default_factory=dict)


class PaperDetector:
    def __init__(self, config=None):
        self.min_area_ratio = 0.14
        self.max_area_ratio = 0.985
        self.approx_epsilon = 0.02

    def detect(self, preprocessed_result) -> DetectionResult:
        """Main detection pipeline. Returns DetectionResult."""
        try:
            shape = preprocessed_result.gray.shape

            # 1. Prioritas tertinggi: 4 marker konsentris sejati (3 kotak bersarang)
            concentric = self._detect_concentric_markers(preprocessed_result)
            if (
                concentric.success
                and concentric.corners is not None
                and self._valid_quad(concentric.corners, shape, strict=True, is_marker_quad=True)
            ):
                return concentric

            # 2. Fallback: deteksi tepi luar kertas (Otsu terang + Canny) vs marker blob
            contour = self._detect_via_largest_contour(preprocessed_result)
            marker = self._detect_via_registration_markers(preprocessed_result)

            contour_ok = (
                contour.success
                and contour.corners is not None
                and self._valid_quad(contour.corners, shape, strict=True)
            )
            marker_ok = (
                marker.success
                and marker.corners is not None
                and self._valid_quad(marker.corners, shape, strict=True, is_marker_quad=True)
            )

            if marker_ok and contour_ok:
                m_area = self._quad_area(marker.corners)
                c_area = self._quad_area(contour.corners)
                # Marker yang valid berada di dalam tepi kertas (~60%-98% luas kertas)
                markers_consistent = self._markers_inside(contour.corners, marker.registration_markers)
                if markers_consistent and (0.58 * c_area <= m_area <= 0.98 * c_area):
                    return marker
                return contour

            if contour_ok:
                return contour
            if marker_ok:
                return marker

            # 3. Kemiringan ekstrem (mis. yaw/pitch ±30°): cek versi longgar
            if concentric.success and concentric.corners is not None and self._valid_quad(
                concentric.corners, shape, is_marker_quad=True
            ):
                concentric.confidence = 0.75
                return concentric

            if contour.success and contour.corners is not None and self._valid_quad(contour.corners, shape):
                contour.confidence = 0.55
                return contour

            if marker.success and marker.corners is not None and self._valid_quad(
                marker.corners, shape, is_marker_quad=True
            ):
                marker.confidence = 0.55
                return marker

            # 4. Upaya terakhir: kontur berbasis threshold (tetap tolak kotak NIM)
            res = self._detect_via_largest_contour_relaxed(preprocessed_result)
            if res.success and self._valid_quad(res.corners, shape, strict=True):
                return res

            return DetectionResult(
                success=False,
                error_message="Gagal mendeteksi lembar/marker. Pastikan 4 marker sudut terlihat, kertas utuh, dan foto cukup terang.",
                confidence=0.0,
            )
        except Exception as e:
            logger.exception("Paper detection error")
            return DetectionResult(success=False, error_message=str(e))

    # ------------------------------------------------------------------
    # Binary preparation
    # ------------------------------------------------------------------

    def _binaries_for_concentric(self, preprocessed_result) -> List[np.ndarray]:
        """Clean inverted binaries without heavy closing so nested rings stay intact."""
        g = preprocessed_result.gray
        blur = cv2.GaussianBlur(g, (3, 3), 0)
        cands = [
            cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 51, 12),
            cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 10),
        ]
        _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        cands.append(otsu)

        eg = getattr(preprocessed_result, "enhanced_gray", None)
        if eg is not None:
            eb = cv2.GaussianBlur(eg, (3, 3), 0)
            cands.append(
                cv2.adaptiveThreshold(eb, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 10)
            )
        return cands

    def _binaries(self, preprocessed_result):
        cands = []
        if getattr(preprocessed_result, "threshold", None) is not None:
            cands.append(preprocessed_result.threshold)
        imd = getattr(preprocessed_result, "intermediate_images", {}) or {}
        for k in ("thresh_otsu", "thresh_adaptive", "denoised", "enhanced"):
            im = imd.get(k)
            if im is None:
                continue
            if k in ("denoised", "enhanced"):
                _, b = cv2.threshold(im, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                cands.append(b)
            else:
                cands.append(im)
        g = preprocessed_result.gray
        cands.append(cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 7))
        return cands

    # ------------------------------------------------------------------
    # Pass 1: Concentric registration markers (RETR_TREE 3-layer square)
    # ------------------------------------------------------------------

    def _detect_concentric_markers(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total_area = float(h * w)
        min_a = total_area * 0.00018
        max_a = total_area * 0.025

        best_quad = None
        best_markers = []
        best_score = -1.0

        for th in self._binaries_for_concentric(preprocessed_result):
            contours, hierarchy = cv2.findContours(th, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
            if hierarchy is None or len(contours) < 4:
                continue
            hier = hierarchy[0]
            candidates = []

            for i, cnt in enumerate(contours):
                child = int(hier[i][2])
                if child == -1:
                    continue
                # Cari grandchild (inti hitam di dalam ring putih)
                gc = int(hier[child][2])
                if gc == -1:
                    continue

                area = cv2.contourArea(cnt)
                if not (min_a <= area <= max_a):
                    continue

                rect = cv2.minAreaRect(cnt)
                (_, _), (rw, rh), _ = rect
                if rw < 6 or rh < 6:
                    continue
                rect_ratio = max(rw, rh) / max(min(rw, rh), 1e-6)
                if rect_ratio > 1.85:
                    continue

                extent = area / (rw * rh + 1e-6)
                hull_a = cv2.contourArea(cv2.convexHull(cnt)) + 1e-6
                solidity = area / hull_a
                if extent < 0.62 or solidity < 0.72:
                    continue

                child_area = cv2.contourArea(contours[child])
                # Ambil grandchild terbesar di dalam lubang
                best_gc_idx = gc
                best_gc_area = cv2.contourArea(contours[gc])
                nxt = int(hier[gc][0])
                while nxt != -1:
                    a_nxt = cv2.contourArea(contours[nxt])
                    if a_nxt > best_gc_area:
                        best_gc_area = a_nxt
                        best_gc_idx = nxt
                    nxt = int(hier[nxt][0])

                # Proporsi desain PDF: ring ~0.41*outer, core ~0.10*outer
                r_child = child_area / (area + 1e-6)
                r_core = best_gc_area / (area + 1e-6)
                if not (0.16 <= r_child <= 0.72):
                    continue
                if not (0.02 <= r_core <= 0.40):
                    continue

                m_out = cv2.moments(cnt)
                m_core = cv2.moments(contours[best_gc_idx])
                if m_out["m00"] <= 0 or m_core["m00"] <= 0:
                    continue
                cx = m_out["m10"] / m_out["m00"]
                cy = m_out["m01"] / m_out["m00"]
                gcx = m_core["m10"] / m_core["m00"]
                gcy = m_core["m01"] / m_core["m00"]

                # Pusat inti harus berimpit dengan pusat kotak luar
                center_shift = float(np.hypot(cx - gcx, cy - gcy))
                if center_shift > 0.25 * max(rw, rh):
                    continue

                x, y, cw, ch = cv2.boundingRect(cnt)
                # Gabung kandidat duplikat yang sangat berdekatan
                dup = False
                for ex in candidates:
                    if np.hypot(ex["x"] - cx, ex["y"] - cy) < max(rw, rh) * 0.5:
                        if area > ex["area"]:
                            ex.update({"x": float(cx), "y": float(cy), "w": cw, "h": ch, "area": float(area)})
                        dup = True
                        break
                if not dup:
                    candidates.append(
                        {"x": float(cx), "y": float(cy), "w": cw, "h": ch, "area": float(area)}
                    )

            if len(candidates) < 4:
                continue

            # Batasi ke 12 kandidat terbesar agar pencarian kombinasi selalu cepat
            if len(candidates) > 12:
                candidates = sorted(candidates, key=lambda c: -c["area"])[:12]

            quad, chosen, score = self._select_best_marker_quad(candidates, (h, w))
            if quad is not None and score > best_score:
                best_quad = quad
                best_markers = chosen
                best_score = score

        if best_quad is not None:
            return DetectionResult(
                success=True,
                corners=best_quad,
                registration_markers=best_markers,
                confidence=0.96,
                method="registration_markers",
            )
        return DetectionResult(
            success=False,
            error_message="Marker konsentris tidak ditemukan lengkap",
            method="registration_markers",
        )

    def _select_best_marker_quad(
        self, candidates: List[dict], shape: Tuple[int, int]
    ) -> Tuple[Optional[np.ndarray], List[dict], float]:
        h, w = shape[:2]
        total_area = float(h * w)
        best_quad = None
        best_chosen: List[dict] = []
        best_score = -1.0

        for combo in combinations(candidates, 4):
            areas = [c["area"] for c in combo]
            # 4 marker pada lembar yang sama memiliki ukuran yang relatif sebanding
            size_consistency = min(areas) / (max(areas) + 1e-6)
            if size_consistency < 0.22:
                continue

            raw_pts = np.array([[c["x"], c["y"]] for c in combo], dtype=np.float32)
            ordered = self._order_points(raw_pts)
            if not self._valid_quad(ordered, shape, strict=True, is_marker_quad=True):
                continue

            q_area = self._quad_area(ordered)
            area_ratio = q_area / total_area
            aspect_ratio = self._quad_aspect_ratio(ordered)
            # Rasio ideal pusat 4 marker A4 = 779.89 / 533.27 ≈ 1.462
            aspect_err = abs(aspect_ratio - 1.462)

            e = [float(np.linalg.norm(ordered[(i + 1) % 4] - ordered[i])) for i in range(4)]
            opp_sim = 0.5 * (
                min(e[0], e[2]) / (max(e[0], e[2]) + 1e-6)
                + min(e[1], e[3]) / (max(e[1], e[3]) + 1e-6)
            )
            if opp_sim < 0.45:
                continue

            score = (
                area_ratio * 2.5
                + size_consistency * 1.2
                + opp_sim * 1.0
                - aspect_err * 1.5
            )
            if score > best_score:
                best_score = score
                best_quad = ordered
                best_chosen = self._match_markers_to_quad(ordered, list(combo))

        return best_quad, best_chosen, best_score

    @staticmethod
    def _match_markers_to_quad(quad: np.ndarray, markers: List[dict]) -> List[dict]:
        matched = []
        used = set()
        for pt in quad:
            best_i = min(
                (i for i in range(len(markers)) if i not in used),
                key=lambda i: np.hypot(markers[i]["x"] - pt[0], markers[i]["y"] - pt[1]),
            )
            used.add(best_i)
            matched.append(markers[best_i])
        return matched

    # ------------------------------------------------------------------
    # Pass 2: Legacy / solid marker fallback
    # ------------------------------------------------------------------

    def _detect_via_registration_markers(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total_area = h * w

        for th in self._binaries(preprocessed_result):
            th2 = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)
            contours, _ = cv2.findContours(th2, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

            marker_candidates = []
            min_a = total_area * 0.00025
            max_a = total_area * 0.025
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if not (min_a < area < max_a):
                    continue
                peri = cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
                # Harus menyerupai segiempat (membuang bulatan jawaban yang melingkar)
                if not (4 <= len(approx) <= 5):
                    continue
                (_, _), (rw, rh), _ = cv2.minAreaRect(cnt)
                if rw < 6 or rh < 6:
                    continue
                aspect = max(rw, rh) / (min(rw, rh) + 1e-6)
                if aspect > 1.75:
                    continue
                extent = area / (rw * rh + 1e-6)
                hull_a = cv2.contourArea(cv2.convexHull(cnt)) + 1e-6
                solidity = area / hull_a
                if extent < 0.65 or solidity < 0.78:
                    continue
                m = cv2.moments(cnt)
                if m["m00"] <= 0:
                    continue
                cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
                x, y, cw, ch = cv2.boundingRect(cnt)
                marker_candidates.append({"x": float(cx), "y": float(cy), "w": cw, "h": ch, "area": float(area)})

            if len(marker_candidates) < 4:
                continue

            if len(marker_candidates) > 12:
                marker_candidates = sorted(marker_candidates, key=lambda c: -c["area"])[:12]

            quad, chosen, _ = self._select_best_marker_quad(marker_candidates, (h, w))
            if quad is not None:
                return DetectionResult(
                    success=True,
                    corners=quad,
                    registration_markers=chosen,
                    confidence=0.85,
                    method="registration_markers",
                )

        return DetectionResult(success=False, error_message="Marker registrasi tidak ditemukan lengkap", method="registration")

    # ------------------------------------------------------------------
    # Pass 3: Outer paper contour detection (rejects NIM box)
    # ------------------------------------------------------------------

    def _detect_via_largest_contour(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total = h * w
        best_area, best_pts = 0.0, None

        # A. Masker kertas terang (sangat kuat untuk kertas putih di latar gelap)
        blur_g = cv2.GaussianBlur(g, (7, 7), 0)
        _, bright = cv2.threshold(blur_g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8), iterations=2)
        bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), iterations=1)
        b_cnts, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(b_cnts, key=cv2.contourArea, reverse=True)[:5]:
            area = cv2.contourArea(cnt)
            if area < total * self.min_area_ratio or area > total * self.max_area_ratio:
                continue
            hull = cv2.convexHull(cnt)
            peri = cv2.arcLength(hull, True)
            for eps in (0.015, 0.02, 0.03, 0.04, 0.05):
                approx = cv2.approxPolyDP(hull, eps * peri, True)
                if len(approx) == 4 and area > best_area:
                    pts = self._order_points(approx.reshape(4, 2).astype(np.float32))
                    if self._valid_quad(pts, (h, w), strict=True):
                        best_area, best_pts = area, pts
                        break

        # B. Deteksi tepi Canny
        edge_cands = [preprocessed_result.edges]
        med = float(np.median(blur_g))
        lower = int(min(80, max(15, 0.33 * med)))
        upper = int(min(180, max(lower + 30, 0.85 * med)))
        e2 = cv2.Canny(blur_g, lower, upper)
        edge_cands.append(cv2.dilate(e2, np.ones((3, 3), np.uint8), 1))

        for edges in edge_cands:
            dil = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
            dil = cv2.morphologyEx(dil, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=1)
            contours, _ = cv2.findContours(dil, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < total * self.min_area_ratio or area > total * self.max_area_ratio:
                    continue
                peri = cv2.arcLength(cnt, True)
                for eps in (0.015, 0.02, 0.03, 0.04):
                    approx = cv2.approxPolyDP(cnt, eps * peri, True)
                    if len(approx) == 4 and area > best_area:
                        pts = self._order_points(approx.reshape(4, 2).astype(np.float32))
                        if self._valid_quad(pts, (h, w), strict=True):
                            best_area, best_pts = area, pts

        if best_pts is None:
            return DetectionResult(success=False, error_message="Kontur lembar tidak ditemukan", method="largest_contour")
        return DetectionResult(success=True, corners=best_pts, confidence=0.75, method="largest_contour")

    def _detect_via_largest_contour_relaxed(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total = h * w
        for th in self._binaries(preprocessed_result):
            th2 = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), 2)
            contours, _ = cv2.findContours(th2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < total * self.min_area_ratio or area > total * self.max_area_ratio:
                    continue
                peri = cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
                if len(approx) == 4:
                    pts = self._order_points(approx.reshape(4, 2).astype(np.float32))
                    if self._valid_quad(pts, (h, w), strict=True):
                        return DetectionResult(success=True, corners=pts, confidence=0.55, method="largest_contour_relaxed")
                rect = cv2.minAreaRect(cnt)
                box = cv2.boxPoints(rect).astype(np.float32)
                pts = self._order_points(box)
                if self._valid_quad(pts, (h, w), strict=True) and area > total * 0.25:
                    return DetectionResult(success=True, corners=pts, confidence=0.45, method="min_area_rect")
        return DetectionResult(success=False, error_message="Gagal deteksi tepi lembar", method="relaxed")

    # ------------------------------------------------------------------
    # Geometry helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _quad_area(pts: np.ndarray) -> float:
        return abs(float(cv2.contourArea(np.asarray(pts, dtype=np.float32))))

    @staticmethod
    def _quad_aspect_ratio(pts: np.ndarray) -> float:
        """Ratio of average opposite spans (robust to perspective tilt)."""
        pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
        e0 = float(np.linalg.norm(pts[1] - pts[0]))
        e1 = float(np.linalg.norm(pts[2] - pts[1]))
        e2 = float(np.linalg.norm(pts[3] - pts[2]))
        e3 = float(np.linalg.norm(pts[0] - pts[3]))
        span_w = 0.5 * (e0 + e2)
        span_h = 0.5 * (e1 + e3)
        short_s = max(min(span_w, span_h), 1e-6)
        long_s = max(span_w, span_h)
        return long_s / short_s

    @staticmethod
    def _aspect_score(pts: np.ndarray) -> float:
        """Prefer A4-like quads (long/short ~1.12-1.88); rejects NIM box (~2.4)."""
        ratio = PaperDetector._quad_aspect_ratio(pts)
        if 1.18 <= ratio <= 1.78:
            return 1.0
        if 1.08 <= ratio <= 1.92:
            return 0.5
        return 0.0

    @staticmethod
    def _angles_ok(pts: np.ndarray, min_deg: float = 45.0, max_deg: float = 135.0) -> bool:
        pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
        for i in range(4):
            p_prev = pts[(i - 1) % 4]
            p_curr = pts[i]
            p_next = pts[(i + 1) % 4]
            v1 = p_prev - p_curr
            v2 = p_next - p_curr
            n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
            if n1 < 1e-3 or n2 < 1e-3:
                return False
            cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
            deg = float(np.degrees(np.arccos(cos_a)))
            if not (min_deg <= deg <= max_deg):
                return False
        return True

    @staticmethod
    def _markers_inside(quad: np.ndarray, markers: list) -> bool:
        if not markers:
            return False
        poly = np.asarray(quad, dtype=np.float32).reshape(-1, 1, 2)
        inside = 0
        for m in markers:
            x = m.get("x") if isinstance(m, dict) else None
            y = m.get("y") if isinstance(m, dict) else None
            if x is None or y is None:
                continue
            if cv2.pointPolygonTest(poly, (float(x), float(y)), False) >= -8:
                inside += 1
        return inside >= 3

    def _valid_quad(
        self, pts: np.ndarray, shape, strict: bool = False, is_marker_quad: bool = False
    ) -> bool:
        try:
            if pts is None or len(pts) != 4:
                return False
            pts = np.asarray(pts, dtype=np.float32)
            h, w = shape[:2]
            xs, ys = pts[:, 0], pts[:, 1]
            if np.any(xs < -5) or np.any(ys < -5) or np.any(xs > w + 5) or np.any(ys > h + 5):
                return False
            area = abs(cv2.contourArea(pts))
            ratio = area / float(h * w)
            min_ratio = 0.08 if is_marker_quad else (0.14 if strict else 0.10)
            if ratio < min_ratio or ratio > self.max_area_ratio:
                return False
            _, _, bw, bh = cv2.boundingRect(pts)
            if bw < 80 or bh < 80:
                return False
            if not cv2.isContourConvex(pts.reshape(-1, 1, 2)):
                return False
            if not self._angles_ok(pts, 40.0 if not strict else 48.0, 140.0 if not strict else 132.0):
                return False
            if strict:
                edges = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
                diag = np.linalg.norm(pts[2] - pts[0]) + 1e-6
                if min(edges) < 0.15 * diag:
                    return False
                if self._aspect_score(pts) == 0.0:
                    return False
            return True
        except Exception:
            return False

    def _order_points(self, pts: np.ndarray) -> np.ndarray:
        """Order 4 points clockwise [TL, TR, BR, BL] and enforce portrait (short top/bottom)."""
        pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
        center = pts.mean(axis=0)
        angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
        pts = pts[np.argsort(angles)]
        start = int(np.argmin(pts.sum(axis=1)))
        ordered = np.roll(pts, -start, axis=0).astype(np.float32)

        # Jika kertas terfoto rebah (landscape), putar urutan titik 90° agar sisi
        # pendek menjadi lebar atas-bawah dan sisi panjang menjadi tinggi A4.
        avg_w = 0.5 * (
            np.linalg.norm(ordered[1] - ordered[0]) + np.linalg.norm(ordered[2] - ordered[3])
        )
        avg_h = 0.5 * (
            np.linalg.norm(ordered[3] - ordered[0]) + np.linalg.norm(ordered[2] - ordered[1])
        )
        if avg_w > avg_h * 1.08:
            ordered = np.roll(ordered, 1, axis=0).astype(np.float32)

        return ordered