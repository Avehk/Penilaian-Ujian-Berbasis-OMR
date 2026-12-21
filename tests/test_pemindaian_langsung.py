"""
Standalone checks for the Live Scan gate and state machine.

No pytest dependency: run with
    python tests/test_pemindaian_langsung.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.scan_kamera import LiveScanController, MarkerGate, corners_close
from modules.tahap_02_deteksi_kertas import PaperDetector


def make_sheet() -> np.ndarray:
    w, h = 960, 680
    img = np.full((h, w, 3), 255, dtype=np.uint8)
    inset, size = 40, 40
    ring = max(2, int(size * 0.18))
    core = max(1, int(size * 0.34))
    for x, y in (
        (inset, inset),
        (w - inset - size, inset),
        (w - inset - size, h - inset - size),
        (inset, h - inset - size),
    ):
        cv2.rectangle(img, (x, y), (x + size, y + size), (0, 0, 0), -1)
        cv2.rectangle(img, (x + ring, y + ring),
                      (x + size - ring, y + size - ring), (255, 255, 255), -1)
        cv2.rectangle(img, (x + core, y + core),
                      (x + size - core, y + size - core), (0, 0, 0), -1)
    return img


def make_blank() -> np.ndarray:
    return np.full((680, 960, 3), 255, dtype=np.uint8)


def check_gate() -> None:
    controller = LiveScanController()
    good = controller._marker_gate(make_sheet())
    assert good.ok, f"marker gate should accept sheet: {good}"
    assert good.corners is not None and good.corners.shape == (4, 2)
    blank = controller._marker_gate(make_blank())
    assert not blank.ok, "marker gate should reject blank frame"
    print("gate: sheet OK, blank rejected")


def check_corners_close() -> None:
    a = np.array([[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], dtype=np.float32)
    b = a + 0.01
    c = a.copy()
    c[0, 0] = 0.2
    assert corners_close(a, b)
    assert not corners_close(a, c)
    print("corners_close: tolerant to jitter, rejects movement")


def check_state_machine() -> None:
    controller = LiveScanController(min_interval=0.5)
    corners = np.array(
        [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], dtype=np.float32
    )
    gate = MarkerGate(True, corners=corners)
    t = time.monotonic()

    assert controller._should_scan(gate, t) is False
    assert controller._gate_state == "arming"
    assert controller._should_scan(gate, t + 0.5) is False
    assert controller._should_scan(gate, t + 1.2) is True
    assert controller._gate_state == "scanning"
    assert controller._should_scan(gate, t + 1.3) is False

    controller._publish_result({
        "summary": {
            "processing_status": "success",
            "percentage": 100.0,
            "correct": 20,
            "total_questions": 20,
        }
    })
    assert controller._gate_state == "cooldown"
    assert controller._should_scan(gate, t + 1.4) is False

    assert controller._should_scan(MarkerGate(False), t + 2.0) is False
    assert controller._gate_state == "cooldown"
    assert controller._should_scan(MarkerGate(False), t + 2.3) is False
    assert controller._gate_state == "idle"

    assert controller._should_scan(gate, t + 2.6, force=True) is True
    controller._publish_result({"summary": {"processing_status": "success"}})
    assert controller._should_scan(MarkerGate(False), t + 3.2, force=True) is False
    print("state machine: one scan per sheet, re-arm, force skips hold but needs a sheet")


def check_skew_guard() -> None:
    straight = np.array([[40, 40], [920, 40], [920, 640], [40, 640]], dtype=np.float32)
    skewed = np.array(
        [[73, 470], [1513, 157], [1471, 2057], [494, 1981]], dtype=np.float32
    )
    normal = PaperDetector.analyze_skew(straight)
    severe = PaperDetector.analyze_skew(skewed)
    assert normal["level"] == "normal", normal
    assert severe["level"] == "severe", severe
    print("skew guard:", normal["deviation"], severe["deviation"], "deg")

    corners = np.array([[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], dtype=np.float32)
    t = time.monotonic()
    bad_gate = MarkerGate(True, corners=corners, pixel_corners=skewed)
    c = LiveScanController(min_interval=0.5)
    assert c._should_scan(bad_gate, t, force=False) is False
    assert c._should_scan(bad_gate, t, force=True) is True

    good_gate = MarkerGate(True, corners=corners, pixel_corners=straight)
    c2 = LiveScanController(min_interval=0.5)
    assert c2._should_scan(good_gate, t, force=False) is False
    assert c2._should_scan(good_gate, t + 1.2, force=False) is True
    print("skew guard: auto held on severe, force works, normal still auto-scans")


def check_saved_flag() -> None:
    controller = LiveScanController()
    controller._publish_result({
        "summary": {"processing_status": "success", "percentage": 90.0}
    })
    snap = controller.snapshot()
    assert snap.result_id == 1
    assert snap.saved is False
    controller.mark_saved(snap.result_id)
    assert controller.snapshot().saved is True
    print("saved flag: mark_saved works")


if __name__ == "__main__":
    check_gate()
    check_corners_close()
    check_state_machine()
    check_skew_guard()
    check_saved_flag()
    print("ALL LIVE SCAN CHECKS OK")
