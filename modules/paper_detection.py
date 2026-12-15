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
        self.min_area_ratio = 0.20
        self.max_area_ratio = 0.995
        self.approx_epsilon = 0.02

    def detect(self, preprocessed_result) -> DetectionResult:
        """Main detection pipeline. Returns DetectionResult."""
        try:
            for fn in (self._detect_via_registration_markers, self._detect_via_largest_contour):
                res = fn(preprocessed_result)
                if res.success and res.corners is not None:
                    # validate corners
                    if self._valid_quad(res.corners, preprocessed_result.gray.shape):
                        return res
            # last resort: try with alternative threshold
            res = self._detect_via_largest_contour_relaxed(preprocessed_result)
            if res.success:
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
            contours, _ = cv2.findContours(th2, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

            marker_candidates = []
            min_a = total_area * 0.00012
            max_a = total_area * 0.03
            for cnt in contours:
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
        e2 = cv2.Canny(cv2.GaussianBlur(eg, (5, 5), 0), 30, 120)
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
                if area < total * 0.15:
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

    def _valid_quad(self, pts: np.ndarray, shape) -> bool:
        try:
            if pts is None or len(pts) != 4:
                return False
            h, w = shape[:2]
            xs, ys = pts[:, 0], pts[:, 1]
            if np.any(xs < -5) or np.any(ys < -5) or np.any(xs > w + 5) or np.any(ys > h + 5):
                return False
            area = abs(cv2.contourArea(pts.astype(np.float32)))
            if area < (h * w * 0.10):
                return False
            # check it's reasonably convex-ish by comparing to bounding rect
            x, y, bw, bh = cv2.boundingRect(pts.astype(np.float32))
            if bw < 50 or bh < 50:
                return False
            return True
        except Exception:
            return False

    def _order_points(self, pts: np.ndarray) -> np.ndarray:
        rect = np.zeros((4, 2), dtype=np.float32)
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]   # tl
        rect[2] = pts[np.argmax(s)]   # br
        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]  # tr
        rect[3] = pts[np.argmax(diff)]  # bl
        return rect
