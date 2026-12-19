"""
Live scan support for the Streamlit scanner page.

The camera stream itself is handled by streamlit-webrtc.  This module is
deliberately free of Streamlit imports so it can be used from the video
callback thread, from the Streamlit script thread, and from unit tests.

The heavy OMR pipeline takes several seconds per sheet, so it must never be
called from the frame callback.  ``LiveScanController`` keeps the newest frame
in a thread-safe slot, runs a cheap marker gate on it, and executes the real
pipeline in a background worker thread.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

import cv2
import numpy as np

from modules.image_preprocessing import PreprocessingResult
from modules.paper_detection import PaperDetector

logger = logging.getLogger(__name__)

# Gate tuning.  The gate only decides *when* to run the real pipeline.
GATE_MAX_DIM = 960
GATE_MIN_AREA_RATIO = 0.08
GATE_MIN_CONFIDENCE = 0.75
STABLE_HOLD_SECONDS = 1.0
STABLE_CORNER_TOLERANCE = 0.03   # fraction of frame width/height
SHEET_REMOVE_SECONDS = 0.8
PREVIEW_MAX_WIDTH = 800
JPEG_QUALITY = 92

STATUS_COLORS = {
    "idle": (150, 150, 150),
    "no_sheet": (150, 150, 150),
    "detected": (0, 200, 230),
    "skew": (0, 200, 230),
    "scanning": (0, 140, 255),
    "success": (60, 170, 60),
    "error": (50, 50, 220),
}


@dataclass
class MarkerGate:
    """Result of the cheap marker-presence check."""

    ok: bool
    corners: Optional[np.ndarray] = None   # normalized float32 [tl, tr, br, bl]
    area_ratio: float = 0.0
    message: str = ""
    pixel_corners: Optional[np.ndarray] = None
    shape: tuple = (0, 0)

    @property
    def skew(self) -> dict:
        if self.pixel_corners is None:
            return {"level": "normal", "deviation": 0.0, "asymmetry": 0.0}
        return PaperDetector.analyze_skew(self.pixel_corners)


@dataclass
class LiveSnapshot:
    """Immutable-ish view of controller state for the Streamlit thread."""

    status: str
    message: str
    corners: Optional[np.ndarray] = None
    result: Optional[dict] = None
    result_id: int = 0
    saved: bool = False


_GATE_DETECTOR = PaperDetector()


def quick_marker_check(frame: np.ndarray, max_dim: int = GATE_MAX_DIM) -> MarkerGate:
    """Cheap marker gate shared by Live Scan and the Upload/Camera UI."""
    try:
        h, w = frame.shape[:2]
        scale = min(1.0, float(max_dim) / float(max(h, w)))
        if scale < 1.0:
            small = cv2.resize(
                frame, (max(1, int(w * scale)), max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            small = frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small.copy()
        gray = cv2.GaussianBlur(gray, (3, 3), 0)
        gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        threshold = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 7
        )
        edges = cv2.Canny(gray, 50, 150)
        prep = PreprocessingResult(
            original=small, gray=gray, blurred=gray, edges=edges,
            threshold=threshold, enhanced_gray=gray, intermediate_images={},
        )
        det = _GATE_DETECTOR._detect_via_registration_markers(prep)
        if not det.success or det.corners is None:
            return MarkerGate(False, message="Marker registrasi belum lengkap.")
        pts = np.asarray(det.corners, dtype=np.float32).reshape(4, 2)
        area = abs(float(cv2.contourArea(pts))) / float(small.shape[0] * small.shape[1])
        confidence = float(getattr(det, "confidence", 0.0) or 0.0)
        if area < GATE_MIN_AREA_RATIO or confidence < GATE_MIN_CONFIDENCE:
            return MarkerGate(False, message="Marker belum lengkap.", pixel_corners=pts, shape=small.shape[:2])
        norm = pts / np.array([small.shape[1], small.shape[0]], dtype=np.float32)
        return MarkerGate(
            True, corners=norm, area_ratio=area, pixel_corners=pts,
            shape=small.shape[:2],
        )
    except Exception as exc:
        logger.debug("marker gate error: %s", exc)
        return MarkerGate(False, message=str(exc))


def corners_close(a: np.ndarray, b: np.ndarray, tol: float = STABLE_CORNER_TOLERANCE) -> bool:
    """True when two normalized marker quads barely moved."""
    if a is None or b is None:
        return False
    try:
        a = np.asarray(a, dtype=np.float32).reshape(4, 2)
        b = np.asarray(b, dtype=np.float32).reshape(4, 2)
        return bool(np.max(np.linalg.norm(a - b, axis=1)) < tol)
    except Exception:
        return False


def _next_filename() -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    return f"live_{stamp}.jpg"


def _error_output(filename: str, message: str, jpeg: bytes = b"") -> dict:
    """Fallback output when the supplied runner raises unexpectedly."""
    summary = {
        "exam_title": "Live Scan",
        "source_file": filename,
        "processing_status": "needs_review",
        "error_message": message,
        "timestamp": datetime.now().isoformat(),
        "correct": 0,
        "incorrect": 0,
        "blank": 0,
        "multiple": 0,
        "uncertain": 0,
        "score": 0,
        "percentage": 0,
        "total_questions": 0,
        "question_results": [],
        "warnings": [],
    }
    return {
        "summary": summary,
        "annotated_png": None,
        "viz": {},
        "source_bytes": jpeg,
    }


class LiveScanController:
    """Thread-safe bridge between WebRTC frames and the OMR pipeline."""

    def __init__(
        self,
        runner: Optional[Callable[[np.ndarray, str], dict]] = None,
        auto_scan: bool = True,
        min_interval: float = 3.0,
    ) -> None:
        self._lock = threading.RLock()
        self._runner = runner
        self._auto = bool(auto_scan)
        self._min_interval = float(min_interval)
        self._template = None
        self._template_id = None
        self._frame: Optional[np.ndarray] = None
        self._frame_ts = 0.0
        self._snapshot = LiveSnapshot("idle", "Kamera belum aktif.")
        self._stop = threading.Event()
        self._force = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._detector = PaperDetector()
        self._saved_ids: set[int] = set()
        self._gate_state = "idle"
        self._gate_since = 0.0
        self._last_ok_ts = 0.0
        self._last_corners: Optional[np.ndarray] = None
        self._last_scan_ts = 0.0
        self._scan_seq = 0

    # ------------------------------------------------------------------
    # Configuration (called from the Streamlit thread)
    # ------------------------------------------------------------------
    def set_context(
        self,
        template,
        runner: Callable[[np.ndarray, str], dict],
        template_id: Optional[str] = None,
    ) -> None:
        """Refresh template/runner after a Streamlit rerun."""
        with self._lock:
            changed = template_id is not None and template_id != self._template_id
            self._template = template
            self._template_id = template_id if template_id is not None else self._template_id
            self._runner = runner
            if changed:
                # A different template makes the previous grading result stale.
                self._snapshot.result = None
                self._snapshot.result_id = 0
                self._snapshot.saved = False
                self._gate_state = "idle"
                self._last_corners = None

    def set_auto(self, enabled: bool) -> None:
        with self._lock:
            self._auto = bool(enabled)

    def set_min_interval(self, seconds: float) -> None:
        with self._lock:
            self._min_interval = max(1.0, float(seconds))

    # ------------------------------------------------------------------
    # Frame input (called from the WebRTC callback thread)
    # ------------------------------------------------------------------
    def push_frame(self, frame: np.ndarray) -> None:
        if frame is None or getattr(frame, "size", 0) == 0:
            return
        with self._lock:
            self._frame = np.array(frame, copy=True)
            self._frame_ts = time.monotonic()

    def latest_frame(self):
        with self._lock:
            if self._frame is None:
                return None, 0.0
            return self._frame.copy(), self._frame_ts

    def preview(self, frame: np.ndarray) -> np.ndarray:
        """Downscale the frame and draw a lightweight status overlay."""
        if frame is None or getattr(frame, "size", 0) == 0:
            return frame
        h, w = frame.shape[:2]
        scale = min(1.0, PREVIEW_MAX_WIDTH / float(w))
        if scale < 1.0:
            out = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        else:
            out = frame.copy()
        oh, ow = out.shape[:2]

        snap = self.snapshot()
        color = STATUS_COLORS.get(snap.status, STATUS_COLORS["idle"])

        if snap.corners is not None:
            try:
                pts = (np.asarray(snap.corners, dtype=np.float32) * np.array([ow, oh], dtype=np.float32))
                pts = pts.astype(np.int32).reshape(4, 1, 2)
                cv2.polylines(out, [pts], True, color, 2, cv2.LINE_AA)
                for px, py in pts.reshape(4, 2):
                    cv2.circle(out, (int(px), int(py)), 4, color, -1, cv2.LINE_AA)
            except Exception:
                pass

        text = snap.message or ""
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.62
        thickness = 2
        (tw, th), _ = cv2.getTextSize(text, font, font_scale, thickness)
        pad = 8
        cv2.rectangle(out, (0, 0), (min(ow, tw + 2 * pad + 12), th + 2 * pad), (25, 25, 25), -1)
        cv2.putText(out, text, (pad, th + pad), font, font_scale, color, thickness, cv2.LINE_AA)
        cv2.putText(
            out, "Live Scan", (ow - 110, oh - 14), font, 0.5, (255, 255, 255), 1, cv2.LINE_AA
        )
        return out

    # ------------------------------------------------------------------
    # Controls (called from the Streamlit thread)
    # ------------------------------------------------------------------
    def request_scan(self) -> None:
        self._force.set()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                # A STOP followed by START can arrive before the old loop exits;
                # in that case simply resume the existing worker.
                self._stop.clear()
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._worker, name="omr-live-scan", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        """Signal the worker to stop; never join from a WebRTC callback."""
        self._stop.set()
        with self._lock:
            if self._snapshot.status not in ("scanning",):
                self._snapshot.status = "idle"
                self._snapshot.message = "Kamera dihentikan."

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def mark_saved(self, result_id: int) -> None:
        with self._lock:
            self._saved_ids.add(int(result_id))
            if self._snapshot.result_id == int(result_id):
                self._snapshot.saved = True

    def snapshot(self) -> LiveSnapshot:
        with self._lock:
            corners = None
            if self._snapshot.corners is not None:
                corners = np.array(self._snapshot.corners, copy=True)
            return LiveSnapshot(
                status=self._snapshot.status,
                message=self._snapshot.message,
                corners=corners,
                result=self._snapshot.result,
                result_id=self._snapshot.result_id,
                saved=self._snapshot.saved,
            )

    # ------------------------------------------------------------------
    # Internal state helpers
    # ------------------------------------------------------------------
    def _set_status(
        self,
        status: str,
        message: str,
        corners: Optional[np.ndarray] = None,
    ) -> None:
        with self._lock:
            self._snapshot.status = status
            self._snapshot.message = message
            self._snapshot.corners = None if corners is None else np.array(corners, copy=True)

    def _marker_gate(self, frame: np.ndarray) -> MarkerGate:
        return quick_marker_check(frame)

    def _should_scan(self, gate: MarkerGate, now: float, force: bool = False) -> bool:
        """Advance the one-scan-per-sheet state machine."""
        with self._lock:
            state = self._gate_state
            since = self._gate_since
            last = None if self._last_corners is None else np.array(self._last_corners, copy=True)
            last_ok = self._last_ok_ts
            last_scan = self._last_scan_ts
            min_interval = self._min_interval
            auto = self._auto

        if gate.ok:
            if force and now - last_scan >= min_interval:
                # Manual scan skips stability wait and the skew guard.
                with self._lock:
                    self._gate_state = "scanning"
                    self._last_scan_ts = now
                return True
            if gate.skew.get("level") == "severe":
                # Auto-scan is held until the user straightens the sheet.
                with self._lock:
                    if self._gate_state == "idle":
                        self._gate_state = "detected"
                        self._gate_since = now
                return False
            with self._lock:
                self._last_ok_ts = now
                self._last_corners = None if gate.corners is None else np.array(gate.corners, copy=True)

            if not auto:
                if state == "idle":
                    with self._lock:
                        self._gate_state = "detected"
                return False
            if state in ("scanning", "cooldown"):
                return False
            if state == "idle":
                with self._lock:
                    self._gate_state = "arming"
                    self._gate_since = now
                return False
            # state == "arming"
            if corners_close(gate.corners, last) and now - since >= STABLE_HOLD_SECONDS \
                    and now - last_scan >= min_interval:
                with self._lock:
                    self._gate_state = "scanning"
                    self._last_scan_ts = now
                return True
            if not corners_close(gate.corners, last):
                with self._lock:
                    self._gate_since = now
            return False

        # No usable marker quad.  Re-arm only after the sheet has been away
        # for a moment, so a brief occlusion does not trigger a second scan.
        with self._lock:
            if state != "idle" and now - self._last_ok_ts >= SHEET_REMOVE_SECONDS:
                self._gate_state = "idle"
                self._last_corners = None
                self._gate_since = 0.0
        return False

    def _publish_result(self, out: dict) -> None:
        with self._lock:
            self._scan_seq += 1
            result_id = self._scan_seq
            self._snapshot.result = out
            self._snapshot.result_id = result_id
            self._snapshot.saved = result_id in self._saved_ids
            summary = (out or {}).get("summary", {}) or {}
            status = summary.get("processing_status")
            if status == "success":
                pct = float(summary.get("percentage", 0.0) or 0.0)
                self._snapshot.status = "success"
                self._snapshot.message = (
                    f"Selesai: {summary.get('correct', 0)}/{summary.get('total_questions', 0)} "
                    f"benar ({pct:.0f}%)"
                )
            else:
                self._snapshot.status = "error"
                self._snapshot.message = summary.get("error_message") or "Lembar gagal dibaca."
            self._gate_state = "cooldown"

    # ------------------------------------------------------------------
    # Background worker
    # ------------------------------------------------------------------
    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                frame, ts = self.latest_frame()
                if frame is None or time.monotonic() - ts > 2.0:
                    self._set_status("no_sheet", "Menunggu frame kamera...")
                    self._stop.wait(0.25)
                    continue

                gate = self._marker_gate(frame)
                now = time.monotonic()
                force = self._force.is_set()
                should_scan = self._should_scan(gate, now, force=force)
                if should_scan:
                    self._force.clear()
                    # Re-read the newest frame; the gate only authorizes the scan.
                    scan_frame, _ = self.latest_frame()
                    if scan_frame is None:
                        continue
                    self._set_status("scanning", "Memproses lembar...", gate.corners)
                    filename = _next_filename()
                    try:
                        ok, buf = cv2.imencode(
                            ".jpg", scan_frame, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY]
                        )
                        jpeg = buf.tobytes() if ok else b""
                    except Exception:
                        jpeg = b""

                    with self._lock:
                        runner = self._runner
                    if runner is None:
                        out = _error_output(filename, "Pipeline OMR belum siap.", jpeg)
                    else:
                        try:
                            out = runner(scan_frame, filename)
                            if not isinstance(out, dict):
                                raise TypeError("runner mengembalikan nilai bukan dict")
                            out.setdefault("source_bytes", jpeg)
                        except Exception as exc:
                            logger.exception("live scan runner failed")
                            out = _error_output(filename, str(exc), jpeg)
                    self._publish_result(out)
                    continue

                with self._lock:
                    gate_state = self._gate_state
                if gate.ok:
                    if gate.skew.get("level") == "severe":
                        self._set_status("skew", "Miring, sesuaikan kamera.", gate.corners)
                    elif gate_state == "arming":
                        self._set_status("detected", "Lembar terdeteksi, tahan sebentar...", gate.corners)
                    elif gate_state == "cooldown":
                        self._set_status("detected", "Angkat lembar untuk scan berikutnya.", gate.corners)
                    else:
                        self._set_status("detected", "Lembar terdeteksi...", gate.corners)
                else:
                    self._set_status("no_sheet", "Arahkan lembar ke kamera.", None)

                self._stop.wait(0.25)
            except Exception as exc:
                logger.exception("live scan worker error")
                self._set_status("error", f"Gangguan live scan: {exc}")
                self._stop.wait(0.5)


__all__ = [
    "LiveScanController",
    "LiveSnapshot",
    "MarkerGate",
    "corners_close",
    "quick_marker_check",
]
