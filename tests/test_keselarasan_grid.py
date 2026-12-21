"""
Regression checks for local bubble-centre refinement.

No pytest dependency: run with
    python tests/test_keselarasan_grid.py

The global affine correction for skewed photos used to pull the annotation grid
away from the printed bubbles.  It has been removed; every photo now uses the
same local ``_refine_centers`` search.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.alur_utama import OMRPipeline
from modules.buat_template import TemplateBuilder


def test_no_global_affine_refinement() -> None:
    assert not hasattr(OMRPipeline, "_refine_grid_alignment"), (
        "global affine refinement must stay removed: it pushed the grid away "
        "from the bubbles on skewed photos"
    )
    assert hasattr(OMRPipeline, "_refine_centers")


def test_refinement_snaps_to_offset_marks() -> None:
    pipeline = OMRPipeline(TemplateBuilder().get_default_template())
    rng = np.random.default_rng(0)
    base = np.clip(240 + rng.integers(-4, 5, (200, 200)), 0, 255).astype(np.uint8)

    expected = (100, 100)
    marks = [(103, 97), (97, 103), (104, 104), (96, 96)]
    for tx, ty in marks:
        image = base.copy()
        cv2.circle(image, (tx, ty), 10, 40, -1)
        refined = pipeline._refine_centers(
            image, {1: [expected]}, radius=20, max_shift=6
        )[1][0]
        x, y = refined
        assert abs(x - expected[0]) <= 6 and abs(y - expected[1]) <= 6
        assert image[y, x] < 100, (
            f"refined centre {refined} is not on the filled mark at {(tx, ty)}"
        )


def test_refinement_returns_input_without_image() -> None:
    pipeline = OMRPipeline(TemplateBuilder().get_default_template())
    centers = {1: [(50, 60), (70, 80)]}
    assert pipeline._refine_centers(None, centers, radius=20) is centers


def main() -> None:
    test_no_global_affine_refinement()
    test_refinement_snaps_to_offset_marks()
    test_refinement_returns_input_without_image()
    print("ALL GRID ALIGNMENT CHECKS OK")


if __name__ == "__main__":
    main()
