"""
Evaluate the OMR pipeline across a full 360° rotation sweep.

Two sweeps are run:
  * plain in-plane rotation (0..345° every 15°)
  * rotation + a side-tilt perspective + a broad bottom shadow

The sheet and answer key come from the current layout, not the old 37/43
angle test.  Run with:
    python tools/evaluate_rotation_360.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.pipeline import OMRPipeline
from modules.template_builder import TemplateBuilder

SHEET = ROOT / "report_assets" / "sheets" / "peserta_2313510_bersih.jpg"
TEMPLATE = ROOT / "data" / "active_template.json"
OUT = ROOT / "report_assets" / "rotation_360.json"
STEP = 15
TARGET = 100.0


def rotate_image(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    cos = abs(M[0, 0]); sin = abs(M[0, 1])
    nw = int(np.ceil(h * sin + w * cos))
    nh = int(np.ceil(h * cos + w * sin))
    M[0, 2] += nw / 2.0 - center[0]
    M[1, 2] += nh / 2.0 - center[1]
    return cv2.warpAffine(img, M, (nw, nh), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))


def apply_side_tilt(img: np.ndarray, strength: float = 0.06) -> np.ndarray:
    h, w = img.shape[:2]
    dx, dy = int(w * strength), int(h * strength)
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    dst = np.float32([[dx, dy], [w - 1 - dx, 0],
                      [w - 1, h - 1 - dy], [0, h - 1]])
    M = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_CONSTANT,
                               borderValue=(255, 255, 255))


def apply_shadow(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    h = out.shape[0]
    start = int(h * 0.55)
    for y in range(start, h):
        t = (y - start) / max(1, h - start - 1)
        factor = 1.0 - 0.55 * t
        out[y] = np.clip(out[y].astype(np.float32) * factor, 0, 255).astype(np.uint8)
    return out


def run_case(tmpl, angle: int, tilt: bool, shadow: bool) -> dict:
    img = cv2.imread(str(SHEET), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Cannot read {SHEET}")
    frame = rotate_image(img, angle)
    if tilt:
        frame = apply_side_tilt(frame)
    if shadow:
        frame = apply_shadow(frame)
    started = time.perf_counter()
    result = OMRPipeline(tmpl).process(frame, full_visualization=False)
    elapsed = time.perf_counter() - started
    g = result.grading_result
    return {
        "angle": angle,
        "tilt": tilt,
        "shadow": shadow,
        "success": bool(result.success and g is not None),
        "stage": result.stage_reached,
        "error": result.error_message,
        "percentage": None if g is None else float(g.percentage),
        "correct": None if g is None else int(g.correct),
        "blank": None if g is None else int(g.blank),
        "multiple": None if g is None else int(g.multiple),
        "uncertain": None if g is None else int(g.uncertain),
        "warnings": result.warnings,
        "time_s": round(elapsed, 2),
    }


def main() -> None:
    tmpl = TemplateBuilder().import_from_dict(
        json.loads(TEMPLATE.read_text(encoding="utf-8"))
    )
    rows = []
    for angle in range(0, 360, STEP):
        rows.append(run_case(tmpl, angle, tilt=False, shadow=False))
    for angle in range(0, 360, STEP):
        rows.append(run_case(tmpl, angle, tilt=True, shadow=True))

    def summary(tilt):
        items = [r for r in rows if r["tilt"] == tilt]
        acc = [r["percentage"] or 0.0 for r in items]
        ok = sum(1 for a in acc if a >= TARGET)
        return {
            "n": len(items),
            "mean_accuracy": round(float(np.mean(acc)), 2),
            "min_accuracy": round(float(np.min(acc)), 2),
            "at_target": ok,
            "failures": [r["angle"] for r in items if (r["percentage"] or 0.0) < TARGET],
        }

    payload = {
        "source": str(SHEET.relative_to(ROOT)),
        "template": tmpl.title,
        "step_deg": STEP,
        "plain": summary(False),
        "tilt_shadow": summary(True),
        "rows": rows,
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("plain:", payload["plain"])
    print("tilt+shadow:", payload["tilt_shadow"])
    print("saved:", OUT)


if __name__ == "__main__":
    main()
