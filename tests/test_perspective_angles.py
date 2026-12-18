"""
Standalone check for paper detection under simulated 3D tilt.

No pytest dependency: run with
    python tests/test_perspective_angles.py

It warps a known good answer sheet across yaw/pitch combinations and reports
whether the OMR pipeline still grades the answers correctly.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.pipeline import OMRPipeline
from modules.template_builder import TemplateBuilder

SHEET = ROOT / "data" / "scans" / "scan_20261106_193004_peserta_2301_bersih.jpg"
EXPECTED_PERCENTAGE = 100.0
ANGLES = (-30, -15, 0, 15, 30)


def warp_tilt(image: np.ndarray, yaw: float, pitch: float, fill: float = 0.84) -> np.ndarray:
    """Project the sheet through a simple yaw/pitch camera model.

    fill controls how much of the frame the sheet occupies.
    """
    h, w = image.shape[:2]
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])

    yaw_r, pitch_r = math.radians(yaw), math.radians(pitch)
    ry = np.array([
        [math.cos(yaw_r), 0, math.sin(yaw_r)],
        [0, 1, 0],
        [-math.sin(yaw_r), 0, math.cos(yaw_r)],
    ])
    rx = np.array([
        [1, 0, 0],
        [0, math.cos(pitch_r), -math.sin(pitch_r)],
        [0, math.sin(pitch_r), math.cos(pitch_r)],
    ])
    rot = ry @ rx

    plane = np.float32([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]])
    focal, distance = 3.0, 4.0
    projected = []
    for point in plane:
        q = rot @ point
        z = q[2] + distance
        projected.append([focal * q[0] / z, focal * q[1] / z])
    projected = np.float32(projected)

    center = (projected.max(axis=0) + projected.min(axis=0)) / 2.0
    span = projected.max(axis=0) - projected.min(axis=0)
    scale = min(w * fill / span[0], h * fill / span[1])
    dst = (projected - center) * scale + np.float32([w / 2, h / 2])

    matrix = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(image, matrix, (w, h), borderValue=(245, 245, 245))


def main() -> None:
    if not SHEET.exists():
        print(f"SKIP: sample sheet not present in this checkout ({SHEET}).")
        return
    base = cv2.imread(str(SHEET), cv2.IMREAD_COLOR)
    if base is None:
        raise SystemExit(f"Cannot read sample sheet: {SHEET}")
    template = TemplateBuilder().get_default_template()

    ok = wrong = failed = 0
    rows = []
    for pitch in ANGLES:
        line = []
        for yaw in ANGLES:
            tilted = warp_tilt(base, yaw, pitch)
            _, encoded = cv2.imencode(".jpg", tilted, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            result = OMRPipeline(template).process(encoded.tobytes(), full_visualization=False)
            if not result.success:
                failed += 1
                line.append("FAIL")
            elif abs(float(getattr(getattr(result, "grading_result", None), "percentage", -1)) - EXPECTED_PERCENTAGE) < 0.01:
                ok += 1
                line.append("OK")
            else:
                wrong += 1
                line.append("SKOR?")
        rows.append((pitch, line))

    print("columns yaw:", ANGLES)
    for pitch, line in rows:
        print(f"pitch {pitch:>4}: " + "  ".join(f"{v:>4}" for v in line))
    total = len(ANGLES) ** 2
    print(f"OK={ok}/{total}  SKOR?={wrong}  FAIL={failed}")

    # Smaller sheet-in-frame variants (phone photo from farther away).
    for fill in (0.50, 0.70):
        small_ok = small_wrong = small_fail = 0
        print(f"fill={fill}:")
        for pitch in (-30, 0, 30):
            line = []
            for yaw in (-30, 0, 30):
                tilted = warp_tilt(base, yaw, pitch, fill=fill)
                _, encoded = cv2.imencode(".jpg", tilted, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                result = OMRPipeline(template).process(encoded.tobytes(), full_visualization=False)
                if not result.success:
                    small_fail += 1
                    line.append("FAIL")
                elif abs(float(getattr(getattr(result, "grading_result", None), "percentage", -1)) - EXPECTED_PERCENTAGE) < 0.01:
                    small_ok += 1
                    line.append("OK")
                else:
                    small_wrong += 1
                    line.append("SKOR?")
            print(f"  pitch {pitch:>4}: " + "  ".join(f"{v:>4}" for v in line))
        print(f"  OK={small_ok}/9  SKOR?={small_wrong}  FAIL={small_fail}")


if __name__ == "__main__":
    main()
