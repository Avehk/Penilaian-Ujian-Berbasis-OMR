"""
Perspective correction module using OpenCV warpPerspective.
"""
import cv2
import numpy as np
from dataclasses import dataclass
from typing import Optional, Tuple
import logging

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
            if corners is None or len(corners) != 4:
                return WarpResult(
                    success=False,
                    error_message="Invalid corners for perspective correction"
                )

            dst = np.array([
                [0, 0],
                [self.TARGET_WIDTH - 1, 0],
                [self.TARGET_WIDTH - 1, self.TARGET_HEIGHT - 1],
                [0, self.TARGET_HEIGHT - 1]
            ], dtype=np.float32)

            M = cv2.getPerspectiveTransform(corners, dst)
            warped = cv2.warpPerspective(image, M, (self.TARGET_WIDTH, self.TARGET_HEIGHT))

            return WarpResult(
                success=True,
                warped=warped,
                transform_matrix=M,
                output_size=(self.TARGET_WIDTH, self.TARGET_HEIGHT)
            )
        except Exception as e:
            logger.error(f"Perspective correction error: {e}")
            return WarpResult(success=False, error_message=str(e))

    def correct_color(self, color_image: np.ndarray, corners: np.ndarray) -> WarpResult:
        """Apply perspective correction to a color image."""
        return self.correct(color_image, corners)
