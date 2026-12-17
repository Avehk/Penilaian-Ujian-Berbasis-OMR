"""
Perspective correction module using OpenCV warpPerspective.
"""
import logging
from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class WarpResult:
    success: bool
    warped: Optional[np.ndarray] = None
    transform_matrix: Optional[np.ndarray] = None
    output_size: Tuple[int, int] = (0, 0)
    error_message: str = ""


class PerspectiveCorrector:
    # Target output size in pixels (A4 at 150 DPI: 1240x1754)
    TARGET_WIDTH = 1240
    TARGET_HEIGHT = 1754

    def correct(self, image: np.ndarray, corners: np.ndarray) -> WarpResult:
        """Apply perspective transformation to normalize the answer sheet."""
        try:
            if image is None or image.size == 0:
                return WarpResult(
                    success=False,
                    error_message="Empty image for perspective correction",
                )

            if corners is None or len(corners) != 4:
                return WarpResult(
                    success=False,
                    error_message="Invalid corners for perspective correction",
                )

            ordered = self._order_portrait_points(corners)
            ok, reason = self._validate_corners(ordered, image.shape)
            if not ok:
                return WarpResult(success=False, error_message=reason)

            dst = np.array(
                [
                    [0, 0],
                    [self.TARGET_WIDTH - 1, 0],
                    [self.TARGET_WIDTH - 1, self.TARGET_HEIGHT - 1],
                    [0, self.TARGET_HEIGHT - 1],
                ],
                dtype=np.float32,
            )

            M = cv2.getPerspectiveTransform(ordered, dst)
            if abs(float(np.linalg.det(M))) < 1e-8:
                return WarpResult(
                    success=False,
                    error_message="Degenerate perspective transform matrix",
                )

            border_val = (255, 255, 255) if image.ndim == 3 else 255
            warped = cv2.warpPerspective(
                image,
                M,
                (self.TARGET_WIDTH, self.TARGET_HEIGHT),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=border_val,
            )

            return WarpResult(
                success=True,
                warped=warped,
                transform_matrix=M,
                output_size=(self.TARGET_WIDTH, self.TARGET_HEIGHT),
            )
        except Exception as e:
            logger.error(f"Perspective correction error: {e}")
            return WarpResult(success=False, error_message=str(e))

    def correct_color(self, color_image: np.ndarray, corners: np.ndarray) -> WarpResult:
        """Apply perspective correction to a color image."""
        return self.correct(color_image, corners)

    @staticmethod
    def _order_portrait_points(corners: np.ndarray) -> np.ndarray:
        """Ensure corners are float32 clockwise [TL, TR, BR, BL] in portrait orientation."""
        pts = np.asarray(corners, dtype=np.float32).reshape(4, 2)
        center = pts.mean(axis=0)
        angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
        pts = pts[np.argsort(angles)]
        start = int(np.argmin(pts.sum(axis=1)))
        ordered = np.roll(pts, -start, axis=0).astype(np.float32)

        avg_w = 0.5 * (
            np.linalg.norm(ordered[1] - ordered[0])
            + np.linalg.norm(ordered[2] - ordered[3])
        )
        avg_h = 0.5 * (
            np.linalg.norm(ordered[3] - ordered[0])
            + np.linalg.norm(ordered[2] - ordered[1])
        )
        if avg_w > avg_h * 1.08:
            ordered = np.roll(ordered, 1, axis=0).astype(np.float32)

        return ordered

    @staticmethod
    def _validate_corners(corners: np.ndarray, shape: Tuple[int, ...]) -> Tuple[bool, str]:
        if not np.all(np.isfinite(corners)):
            return False, "Non-finite corner coordinates"
        if not cv2.isContourConvex(corners.reshape(-1, 1, 2)):
            return False, "Detected corners do not form a convex quadrilateral"
        area = abs(float(cv2.contourArea(corners)))
        min_area = 0.03 * float(shape[0] * shape[1])
        if area < min_area:
            return False, "Detected quadrilateral area is too small for perspective warp"
        return True, ""