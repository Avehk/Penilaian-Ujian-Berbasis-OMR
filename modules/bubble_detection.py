"""
Bubble detection and fill analysis module.
Robust to filled bubbles, ticks/checkmarks, faint pencil, and anomalies.
Automatic (adaptive) detection — no manual threshold required.
"""
import cv2
import numpy as np
from dataclasses import dataclass
from typing import List, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


@dataclass
class BubbleReading:
    row: int
    col: int
    x: int
    y: int
    radius: int
    fill_density: float
    is_filled: bool
    confidence: float
    status: str  # 'filled', 'empty', 'uncertain'


@dataclass
class QuestionReading:
    question_num: int
    bubbles: List[BubbleReading]
    selected_option: Optional[str]
    option_labels: List[str]
    fill_densities: List[float]
    status: str  # 'valid', 'blank', 'multiple', 'uncertain'
    confidence: float
    raw_fills: List[bool]


class BubbleDetector:
    def __init__(self, fill_threshold: Optional[float] = None, confidence_high: float = 0.70,
                 confidence_medium: float = 0.40):
        self.fill_threshold = fill_threshold  # None => auto
        self.confidence_high = confidence_high
        self.confidence_medium = confidence_medium

    def _ink_from_gray_roi(
        self,
        region_gray: np.ndarray,
        mask: np.ndarray,
        paper_bg: Optional[float] = None,
    ) -> float:
        """Mark strength from grayscale ROI (0-1). Robust to solid fills and illumination."""
        total = int(np.count_nonzero(mask))
        if total <= 0 or region_gray.size == 0:
            return 0.0
        vals = region_gray[mask > 0].astype(np.float32)
        local_bg = float(np.percentile(vals, 85))
        # Gunakan latar kertas di luar bulatan agar bulatan hitam penuh tidak membuat bg ikut hitam
        bg = max(local_bg, float(paper_bg)) if paper_bg is not None else max(local_bg, 180.0)
        bg = max(bg, 160.0)
        # darkness relative to paper background
        dark = np.clip(bg - vals, 0, 255) / bg
        # use upper tail (ink pixels) to tolerate small ticks AND solid fills
        score = float(np.percentile(dark, 80)) * 0.5 + float(np.mean(dark > 0.25)) * 0.8
        return max(0.0, min(1.0, score))

    def _ink_from_binary_roi(self, region: np.ndarray, mask: np.ndarray) -> float:
        total = int(np.count_nonzero(mask))
        if total <= 0 or region.size == 0:
            return 0.0
        vals = region[mask > 0]
        white_ratio = float(np.count_nonzero(vals >= 128)) / total  # INV ink
        plain_ratio = 1.0 - white_ratio
        # prefer INV; flip only when clearly inverted
        if plain_ratio > 0.25 and white_ratio > 0.85:
            return plain_ratio
        return white_ratio

    def analyze_bubble(self, image: np.ndarray, cx: int, cy: int,
                       radius: int = 10, binary_hint: Optional[np.ndarray] = None) -> BubbleReading:
        """
        Measure mark strength. Accepts grayscale/threshold image.
        Uses inner-vs-ring scoring and external paper background reference
        to ignore printed bubble outlines and handle solid fills cleanly.
        """
        cx, cy, radius = int(cx), int(cy), int(max(4, radius))
        if image is None or image.size == 0:
            return BubbleReading(0, 0, cx, cy, radius, 0.0, False, 0.0, "uncertain")

        h, w = image.shape[:2]
        x1 = max(0, cx - radius); y1 = max(0, cy - radius)
        x2 = min(w, cx + radius); y2 = min(h, cy + radius)
        region = image[y1:y2, x1:x2]
        if region.size == 0:
            return BubbleReading(0, 0, cx, cy, radius, 0.0, False, 0.0, "uncertain")

        base = np.zeros(region.shape[:2], dtype=np.uint8)
        rcx, rcy = cx - x1, cy - y1
        r_outer = max(2, int(radius * 0.88))
        r_inner = max(2, int(radius * 0.52))
        r_core = max(2, int(radius * 0.72))
        cv2.circle(base, (rcx, rcy), r_outer, 255, -1)
        inner = np.zeros_like(base); cv2.circle(inner, (rcx, rcy), r_inner, 255, -1)
        core = np.zeros_like(base); cv2.circle(core, (rcx, rcy), r_core, 255, -1)
        ring = cv2.subtract(base, core)

        if region.ndim == 3:
            region_g = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        else:
            region_g = region

        is_binary_like = False
        vals_s = region_g[base > 0]
        if vals_s.size:
            if len(np.unique(vals_s)) <= 4:
                is_binary_like = True

        if is_binary_like:
            d_core = self._ink_from_binary_roi(region_g, core)
            d_inner = self._ink_from_binary_roi(region_g, inner)
            d_ring = self._ink_from_binary_roi(region_g, ring)
            outline_pen = min(d_ring, 0.45) * 0.55
            mark_score = max(0.0, 0.6 * d_core + 0.25 * d_inner + 0.15 * d_ring - outline_pen)
            ink = ((region_g >= 128) & (base > 0)).astype(np.uint8) * 255
            cnts, _ = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            blob = 0.0
            if cnts:
                blob = float(max(cv2.contourArea(c) for c in cnts)) / max(1, int(np.count_nonzero(base)))
            ink_core = ((region_g >= 128) & (core > 0)).astype(np.uint8) * 255
            cnts2, _ = cv2.findContours(ink_core, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            blob_core = float(max((cv2.contourArea(c) for c in cnts2), default=0.0)) / max(1, int(np.count_nonzero(core)))
            mark_score = max(mark_score, 0.45 * mark_score + 0.55 * max(blob, blob_core))
            if d_core < 0.08 and d_inner < 0.08 and blob_core < 0.08:
                mark_score = min(mark_score, 0.06 + blob * 0.2)
        else:
            # Ambil referensi latar kertas di sekitar bulatan agar bulatan hitam penuh tidak menekan bg
            pad = int(round(radius * 1.6))
            px1, py1 = max(0, cx - pad), max(0, cy - pad)
            px2, py2 = min(w, cx + pad), min(h, cy + pad)
            outer_patch = image[py1:py2, px1:px2]
            if outer_patch.ndim == 3:
                outer_patch = cv2.cvtColor(outer_patch, cv2.COLOR_BGR2GRAY)
            paper_bg = float(np.percentile(outer_patch, 90)) if outer_patch.size else 220.0
            paper_bg = max(paper_bg, 180.0)

            s_core = self._ink_from_gray_roi(region_g, core, paper_bg=paper_bg)
            s_inner = self._ink_from_gray_roi(region_g, inner, paper_bg=paper_bg)
            s_ring = self._ink_from_gray_roi(region_g, ring, paper_bg=paper_bg)
            mark_score = 0.65 * s_core + 0.25 * s_inner + 0.10 * max(0.0, s_ring - 0.15)

        mark_score = float(max(0.0, min(1.0, mark_score)))

        if self.fill_threshold is None:
            is_filled = mark_score >= 0.14
            conf = min(1.0, mark_score / 0.38) if is_filled else min(1.0, 1.0 - mark_score * 0.5)
            status = "filled" if is_filled else "empty"
        else:
            th = float(self.fill_threshold)
            is_filled = mark_score >= th
            conf = min(1.0, abs(mark_score - th) / 0.30)
            status = "filled" if is_filled else "empty"

        return BubbleReading(0, 0, cx, cy, radius, mark_score, bool(is_filled), float(conf), status)
    
    def analyze_question(self, image: np.ndarray, bubble_centers: List[Tuple[int, int]],
                         option_labels: List[str], question_num: int,
                         radius: int = 10) -> QuestionReading:
        readings: List[BubbleReading] = []
        for i, (cx, cy) in enumerate(bubble_centers):
            r = self.analyze_bubble(image, int(cx), int(cy), int(radius))
            r.row = question_num; r.col = i
            readings.append(r)

        fills = [r.fill_density for r in readings]
        if not fills:
            return QuestionReading(question_num, readings, None, option_labels, fills, "blank", 0.0, [])

        if self.fill_threshold is None:
            selected, status, conf, raw = self._decide_auto(fills)
        else:
            selected, status, conf, raw = self._decide_manual(fills, float(self.fill_threshold))

        selected_label = option_labels[selected] if (selected is not None and selected < len(option_labels)) else None
        return QuestionReading(question_num, readings, selected_label, option_labels, fills, status, float(conf), raw)

    def _decide_auto(self, fills: List[float]):
        arr = np.array(fills, dtype=np.float32)
        n = len(arr)
        order = np.argsort(arr)[::-1]
        top_i = int(order[0]); top = float(arr[top_i])
        second = float(arr[order[1]]) if n > 1 else 0.0
        med = float(np.median(arr))
        rest = np.delete(arr, top_i)
        rest_max = float(np.max(rest)) if rest.size else 0.0
        rest_mean = float(np.mean(rest)) if rest.size else 0.0
        baseline = max(med, rest_mean)
        spread = top - second
        raw = [False] * n

        abs_min = 0.10
        rel_min = baseline + max(0.05, baseline * 0.25)
        min_fill = max(abs_min, rel_min)
        clear_sep = max(0.05, min(0.18, top * 0.25, baseline * 0.5 + 0.08))
        multiple_margin = max(0.045, min(0.15, top * 0.18))

        if (top - baseline) < 0.05 and top < max(0.14, baseline + 0.07):
            return None, "blank", float(max(0.0, 1.0 - max(0.0, top - baseline) / 0.07)), raw
        if top < min_fill:
            return None, "blank", float(max(0.0, 1.0 - top / max(min_fill, 1e-6))), raw
        if second >= min_fill and (top - second) <= multiple_margin:
            raw[top_i] = True; raw[int(order[1])] = True
            for idx in order[2:]:
                if float(arr[int(idx)]) >= min_fill and (top - float(arr[int(idx)])) <= multiple_margin:
                    raw[int(idx)] = True
            return None, "multiple", float(max(0.4, 1.0 - (top - second) / max(top, 1e-6))), raw
        if spread >= clear_sep and (top - rest_max) >= max(0.04, clear_sep * 0.65):
            raw[top_i] = True
            conf = 0.55 + 0.45 * min(1.0, spread / max(0.10, 1e-6))
            conf = min(1.0, conf * (0.7 + 0.3 * min(1.0, top / 0.22)))
            return top_i, "valid", float(conf), raw
        if (top - baseline) >= 0.08 and spread >= 0.045 and top >= 0.13:
            raw[top_i] = True
            conf = 0.5 + 0.3 * min(1.0, spread / 0.09) + 0.2 * min(1.0, (top - baseline) / 0.15)
            return top_i, "valid", float(min(0.92, conf)), raw
        if top >= min_fill:
            raw[top_i] = True
            return None, "uncertain", float(max(0.15, min(0.6, spread / max(0.09, 1e-6)))), raw
        return None, "blank", 0.5, raw

    def _decide_manual(self, fills: List[float], thresh: float):
        arr = np.array(fills, dtype=np.float32)
        raw = [bool(v >= thresh) for v in arr]
        idxs = [i for i, v in enumerate(raw) if v]
        if len(idxs) == 0: return None, "blank", 0.8, raw
        if len(idxs) > 1: return None, "multiple", 0.7, raw
        i = idxs[0]
        return i, "valid", float(min(1.0, (arr[i]-thresh)/0.3 + 0.5)), raw

    def compute_adaptive_threshold(self, _thresh_image: np.ndarray, _bubble_centers: List[Tuple]) -> float:
        return 0.35

    def calibrate_threshold(self, threshold: float):
        self.fill_threshold = max(0.05, min(0.95, float(threshold)))
