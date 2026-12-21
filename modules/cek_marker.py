"""Pemeriksaan cepat keberadaan empat marker registrasi pada lembar jawaban.

Dipakai halaman Pindai & Nilai untuk pre-flight foto unggahan dan kamera:
memeriksa kemiringan lembar sebelum pipeline OMR penuh dijalankan.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from modules.tahap_01_proses_gambar import ImagePreprocessor
from modules.tahap_02_deteksi_kertas import PaperDetector

logger = logging.getLogger(__name__)

GATE_MAX_DIM = 960
GATE_MIN_AREA_RATIO = 0.08
GATE_MIN_CONFIDENCE = 0.75

_GATE_DETECTOR = PaperDetector()


@dataclass
class MarkerGate:
    """Hasil pemeriksaan cepat marker registrasi."""

    ok: bool
    corners: Optional[np.ndarray] = None   # float32 ternormalisasi [tl, tr, br, bl]
    area_ratio: float = 0.0
    message: str = ""
    pixel_corners: Optional[np.ndarray] = None
    shape: tuple = (0, 0)

    @property
    def skew(self) -> dict:
        if self.pixel_corners is None:
            return {"level": "normal", "deviation": 0.0, "asymmetry": 0.0}
        return PaperDetector.analyze_skew(self.pixel_corners)


def quick_marker_check(frame: np.ndarray, max_dim: int = GATE_MAX_DIM) -> MarkerGate:
    """Periksa keberadaan empat marker dan kembalikan sudut ternormalisasi.

    Memakai praproses yang sama dengan pipeline agar foto yang sangat miring
    tidak salah diklasifikasikan sebagai hanya agak miring.
    """
    try:
        h, w = frame.shape[:2]
        scale = min(1.0, float(max_dim * 2) / float(max(h, w)))
        small = cv2.resize(
            frame, (max(1, int(w * scale)), max(1, int(h * scale))),
            interpolation=cv2.INTER_AREA,
        ) if scale < 1.0 else frame
        prep = ImagePreprocessor().preprocess(small)
        det = _GATE_DETECTOR._detect_via_registration_markers(prep)
        if not det.success or det.corners is None:
            return MarkerGate(False, message="Marker registrasi belum lengkap.")
        gh, gw = prep.gray.shape[:2]
        pts = np.asarray(det.corners, dtype=np.float32).reshape(4, 2)
        area = abs(float(cv2.contourArea(pts))) / float(gh * gw)
        confidence = float(getattr(det, "confidence", 0.0) or 0.0)
        if area < GATE_MIN_AREA_RATIO or confidence < GATE_MIN_CONFIDENCE:
            return MarkerGate(False, message="Marker belum lengkap.", pixel_corners=pts, shape=(gh, gw))
        norm = pts / np.array([gw, gh], dtype=np.float32)
        return MarkerGate(
            True, corners=norm, area_ratio=area, pixel_corners=pts,
            shape=(gh, gw),
        )
    except Exception as exc:
        logger.debug("pemeriksaan marker gagal: %s", exc)
        return MarkerGate(False, message=str(exc))
