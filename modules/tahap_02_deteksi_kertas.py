"""
Paper and registration marker detection module.
Detects answer sheet boundaries and registration markers using OpenCV.
Robust to phone photos, small images (after upscale), and imperfect lighting.
"""
import cv2
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, Tuple, List
import logging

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
        self.min_area_ratio = 0.08
        self.max_area_ratio = 0.995
        self.approx_epsilon = 0.02

    def detect(self, preprocessed_result) -> DetectionResult:
        """Main detection pipeline. Returns DetectionResult."""
        try:
            shape = preprocessed_result.gray.shape
            marker = self._detect_via_registration_markers(preprocessed_result)
            contour = self._detect_via_largest_contour(preprocessed_result)

            marker_ok = (
                marker.success and marker.corners is not None
                and self._valid_quad(marker.corners, shape, strict=True)
            )
            contour_ok = (
                contour.success and contour.corners is not None
                and self._valid_quad(contour.corners, shape, strict=True)
            )

            if marker_ok and contour_ok:
                m_area = self._quad_area(marker.corners)
                c_area = self._quad_area(contour.corners)
                markers_consistent = self._markers_inside(marker.corners, marker.registration_markers)
                # Only trust markers when they span a larger, A4-like quad than
                # the contour. Otherwise the contour is the safer paper edge.
                if m_area >= c_area * 1.1 and markers_consistent:
                    return marker
                return contour
            if marker_ok:
                return marker
            if contour_ok:
                return contour

            # Extreme tilt may fail the strict A4 checks. Accept a looser
            # marker/contour quad before falling back to the relaxed contour.
            if marker.success and marker.corners is not None and self._valid_quad(marker.corners, shape):
                marker.confidence = 0.6
                return marker
            if contour.success and contour.corners is not None and self._valid_quad(contour.corners, shape):
                contour.confidence = 0.5
                return contour

            # last resort: try with alternative threshold
            res = self._detect_via_largest_contour_relaxed(preprocessed_result)
            if res.success and self._valid_quad(res.corners, shape):
                return res
            return DetectionResult(
                success=False,
                error_message="Gagal mendeteksi lembar/marker. Pastikan 4 marker sudut terlihat, kertas utuh, dan foto cukup terang.",
                confidence=0.0,
            )
        except Exception as e:
            logger.exception("Paper detection error")
            return DetectionResult(success=False, error_message=str(e))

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
        # also raw gray adaptive
        g = preprocessed_result.gray
        cands.append(cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 7))
        return cands

    def _detect_via_registration_markers(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total_area = h * w

        for th in self._binaries(preprocessed_result):
            # markers are dark squares -> should appear as white blobs in INV
            # close/open to consolidate
            th2 = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
            contours, hierarchy = cv2.findContours(th2, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            if hierarchy is None:
                continue
            hierarchy = hierarchy[0]

            marker_candidates = []
            min_a = total_area * 0.00012
            max_a = total_area * 0.03
            for idx, cnt in enumerate(contours):
                area = cv2.contourArea(cnt)
                if not (min_a < area < max_a):
                    continue
                x, y, cw, ch = cv2.boundingRect(cnt)
                aspect = cw / (ch + 1e-6)
                if not (0.45 < aspect < 2.2):
                    continue
                # solidity/extent filters
                rect_area = cw * ch + 1e-6
                extent = area / rect_area
                hull = cv2.convexHull(cnt)
                hull_a = cv2.contourArea(hull) + 1e-6
                solidity = area / hull_a
                if extent < 0.35 or solidity < 0.55:
                    continue
                # A printed registration marker is a black square with a white
                # ring and a black core.  Requiring an inner hole rejects dark
                # blobs from shadows or paper edges, which otherwise win the
                # corner selection on side-lit photos.
                child = hierarchy[idx][2]
                has_hole = False
                while child != -1:
                    child_area = cv2.contourArea(contours[child])
                    if 0.05 * area < child_area < 0.60 * area:
                        has_hole = True
                        break
                    child = hierarchy[child][0]
                if not has_hole:
                    continue
                cx, cy = x + cw // 2, y + ch // 2
                marker_candidates.append({"x": cx, "y": cy, "w": cw, "h": ch, "area": area})

            if len(marker_candidates) < 4:
                continue

            cx_mid, cy_mid = w // 2, h // 2
            corners_found = {"tl": [], "tr": [], "bl": [], "br": []}
            for m in marker_candidates:
                if m["x"] < cx_mid and m["y"] < cy_mid:
                    corners_found["tl"].append(m)
                elif m["x"] >= cx_mid and m["y"] < cy_mid:
                    corners_found["tr"].append(m)
                elif m["x"] < cx_mid and m["y"] >= cy_mid:
                    corners_found["bl"].append(m)
                else:
                    corners_found["br"].append(m)

            if not all(corners_found[k] for k in ("tl", "tr", "bl", "br")):
                # Strong perspective can push two markers into the same image
                # quadrant. Fall back to geometric ordering of the 4 best blobs.
                if len(marker_candidates) >= 4:
                    chosen = sorted(
                        marker_candidates,
                        key=lambda m: -float(m["area"]),
                    )[:4]
                    coords = np.array([[m["x"], m["y"]] for m in chosen], dtype=np.float32)
                    corners = self._order_points(coords)
                    if self._valid_quad(corners, g.shape):
                        return DetectionResult(
                            success=True, corners=corners,
                            registration_markers=chosen,
                            confidence=0.8, method="registration_markers",
                        )
                continue

            def best(lst, corner):
                if corner == "tl":
                    return min(lst, key=lambda m: m["x"] + m["y"])
                if corner == "tr":
                    return min(lst, key=lambda m: (w - m["x"]) + m["y"])
                if corner == "bl":
                    return min(lst, key=lambda m: m["x"] + (h - m["y"]))
                return min(lst, key=lambda m: (w - m["x"]) + (h - m["y"]))

            tl, tr, bl, br = [best(corners_found[k], k) for k in ("tl", "tr", "bl", "br")]
            corners = np.array(
                [[tl["x"], tl["y"]], [tr["x"], tr["y"]], [br["x"], br["y"]], [bl["x"], bl["y"]]],
                dtype=np.float32,
            )
            if self._valid_quad(corners, g.shape):
                return DetectionResult(
                    success=True, corners=corners,
                    registration_markers=[tl, tr, br, bl],
                    confidence=0.92, method="registration_markers",
                )

        return DetectionResult(success=False, error_message="Marker registrasi tidak ditemukan lengkap", method="registration")

    def _detect_via_largest_contour(self, preprocessed_result) -> DetectionResult:
        h, w = preprocessed_result.gray.shape[:2]
        total = h * w
        best, best_area, best_pts = None, 0, None

        edge_cands = [preprocessed_result.edges]
        imd = getattr(preprocessed_result, "intermediate_images", {}) or {}
        eg = imd.get("enhanced")
        if eg is None:
            eg = preprocessed_result.gray
        med = float(np.median(eg))
        lower = int(max(0, (1.0 - 0.33) * med))
        upper = int(min(255, (1.0 + 0.33) * med))
        if upper - lower < 20:
            lower, upper = max(0, lower - 15), min(255, upper + 15)
        e2 = cv2.Canny(cv2.GaussianBlur(eg, (5, 5), 0), lower, upper)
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
                        if self._valid_quad(pts, (h, w)):
                            best, best_area, best_pts = approx, area, pts

        if best_pts is None:
            return DetectionResult(success=False, error_message="Kontur lembar tidak ditemukan", method="largest_contour")
        return DetectionResult(success=True, corners=best_pts, confidence=0.7, method="largest_contour")

    def _detect_via_largest_contour_relaxed(self, preprocessed_result) -> DetectionResult:
        g = preprocessed_result.gray
        h, w = g.shape[:2]
        total = h * w
        # threshold-based external contour
        for th in self._binaries(preprocessed_result):
            th2 = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), 2)
            contours, _ = cv2.findContours(th2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < total * 0.05:
                    continue
                peri = cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
                if len(approx) == 4:
                    pts = self._order_points(approx.reshape(4, 2).astype(np.float32))
                    if self._valid_quad(pts, (h, w)):
                        return DetectionResult(success=True, corners=pts, confidence=0.55, method="largest_contour_relaxed")
                # fallback: minAreaRect
                rect = cv2.minAreaRect(cnt)
                box = cv2.boxPoints(rect).astype(np.float32)
                pts = self._order_points(box)
                if self._valid_quad(pts, (h, w)) and cv2.contourArea(cnt) > total * 0.25:
                    return DetectionResult(success=True, corners=pts, confidence=0.45, method="min_area_rect")
        return DetectionResult(success=False, error_message="Gagal deteksi tepi lembar", method="relaxed")

    @staticmethod
    def _norm_angle(deg: float) -> float:
        """Fold an angle into [-90, 90) so 89° and -91° compare equally."""
        return float(((deg + 90.0) % 180.0) - 90.0)

    @staticmethod
    def analyze_skew(corners) -> dict:
        """Measure how far a marker quad is from a straight-on A4 photo.

        ``corners`` must be in pixel coordinates and ordered TL, TR, BR, BL.
        The returned ``deviation`` is the largest edge tilt from horizontal or
        vertical; ``asymmetry`` is the largest disagreement between opposite
        edges.  A photo taken from the side has both values elevated.
        """
        try:
            pts = np.asarray(corners, dtype=np.float32).reshape(4, 2)
        except Exception:
            return {"level": "severe", "deviation": 999.0, "asymmetry": 999.0,
                    "top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0}

        def horizontal(a, b):
            dx = float(b[0] - a[0]); dy = float(b[1] - a[1])
            return PaperDetector._norm_angle(np.degrees(np.arctan2(dy, dx)))

        def vertical(a, b):
            # angle away from vertical: 0 means perfectly upright
            dx = float(b[0] - a[0]); dy = float(b[1] - a[1])
            return PaperDetector._norm_angle(np.degrees(np.arctan2(dx, dy)))

        top = horizontal(pts[0], pts[1])
        bottom = horizontal(pts[3], pts[2])
        left = vertical(pts[0], pts[3])
        right = vertical(pts[1], pts[2])
        deviation = max(abs(top), abs(bottom), abs(left), abs(right))
        asymmetry = max(abs(top - bottom), abs(left - right))

        if deviation <= 6.0 and asymmetry <= 6.0:
            level = "normal"
        elif deviation <= 12.0 and asymmetry <= 10.0:
            level = "moderate"
        else:
            level = "severe"
        return {
            "level": level,
            "deviation": round(float(deviation), 2),
            "asymmetry": round(float(asymmetry), 2),
            "top": round(top, 2),
            "bottom": round(bottom, 2),
            "left": round(left, 2),
            "right": round(right, 2),
        }

    @staticmethod
    def _quad_area(pts: np.ndarray) -> float:
        return abs(float(cv2.contourArea(np.asarray(pts, dtype=np.float32))))

    @staticmethod
    def _aspect_score(pts: np.ndarray) -> float:
        """Prefer A4-like quads (long/short side ~1.3-1.7)."""
        pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
        edges = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
        long_side, short_side = max(edges), max(min(edges), 1.0)
        ratio = long_side / short_side
        if 1.2 <= ratio <= 1.8:
            return 1.0
        if 1.0 <= ratio <= 2.2:
            return 0.5
        return 0.0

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
            if cv2.pointPolygonTest(poly, (float(x), float(y)), False) >= -5:
                inside += 1
        return inside >= 3

    def _valid_quad(self, pts: np.ndarray, shape, strict: bool = False) -> bool:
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
            if ratio < (0.06 if strict else 0.04) or ratio > 0.995:
                return False
            x, y, bw, bh = cv2.boundingRect(pts)
            if bw < 50 or bh < 50:
                return False
            if strict:
                if not cv2.isContourConvex(pts.reshape(-1, 1, 2)):
                    return False
                box_ratio = bw / float(bh)
                if not (0.35 <= box_ratio <= 3.0):
                    return False
                edges = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
                diag = np.linalg.norm(pts[2] - pts[0]) + 1e-6
                if min(edges) < 0.06 * diag:
                    return False
                if self._aspect_score(pts) == 0.0:
                    return False
            return True
        except Exception:
            return False

    def _order_points(self, pts: np.ndarray) -> np.ndarray:
        """Order 4 points TL, TR, BR, BL using angle around centroid."""
        pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
        center = pts.mean(axis=0)
        angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
        pts = pts[np.argsort(angles)]
        start = int(np.argmin(pts.sum(axis=1)))
        return np.roll(pts, -start, axis=0).astype(np.float32)
