"""
NIM (Student ID) reader module.
Reads a multi-digit NIM (default 7 digits) where each digit has bubbles 0-9.
"""
import cv2
import numpy as np
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import logging
from modules.bubble_detection import BubbleDetector, BubbleReading

logger = logging.getLogger(__name__)

@dataclass
class DigitReading:
    position: int  # 0-3 (leftmost to rightmost)
    value: Optional[int]  # 0-9 or None if blank/ambiguous
    fill_densities: List[float]
    status: str  # 'valid', 'blank', 'ambiguous', 'uncertain'
    confidence: float

@dataclass
class NIMReading:
    digits: List[DigitReading]
    nim_string: str  # e.g. "2313510" - preserves leading zeros, "???????" if failed
    is_valid: bool
    has_ambiguous: bool
    confidence: float

class NIMReader:
    NUM_DIGITS = 7
    NUM_OPTIONS = 10  # 0-9

    def __init__(self, detector: Optional[BubbleDetector] = None):
        self.detector = detector or BubbleDetector()

    def read_nim(self, thresh_image: np.ndarray,
                 nim_bubble_centers: List[List[Tuple[int, int]]],
                 radius: int = 10) -> NIMReading:
        """
        Read NIM from threshold image.
        nim_bubble_centers: list of digit columns, each containing 10 (cx,cy) for digits 0-9.
        The number of digit columns may vary (7 by default); it is taken from the
        supplied centers so legacy or custom layouts stay readable.
        """
        digit_readings = []
        num_digits = len(nim_bubble_centers) if nim_bubble_centers else self.NUM_DIGITS

        for pos in range(num_digits):
            if pos >= len(nim_bubble_centers):
                digit_readings.append(DigitReading(pos, None, [], 'blank', 0.0))
                continue

            centers = nim_bubble_centers[pos]
            labels = [str(d) for d in range(10)]

            q_reading = self.detector.analyze_question(
                thresh_image, centers, labels, question_num=pos, radius=radius
            )

            if q_reading.status == 'valid' and q_reading.selected_option is not None:
                value = int(q_reading.selected_option)
                status = 'valid'
            elif q_reading.status == 'blank':
                value = None
                status = 'blank'
            elif q_reading.status == 'multiple':
                value = None
                status = 'ambiguous'
            else:
                value = None
                status = 'uncertain'

            digit_readings.append(DigitReading(
                position=pos,
                value=value,
                fill_densities=q_reading.fill_densities,
                status=status,
                confidence=q_reading.confidence
            ))

        nim_chars = []
        has_ambiguous = False
        all_valid = True

        for d in digit_readings:
            if d.status == 'valid' and d.value is not None:
                nim_chars.append(str(d.value))
            elif d.status == 'blank':
                nim_chars.append('_')
                all_valid = False
            else:
                nim_chars.append('?')
                has_ambiguous = True
                all_valid = False

        nim_string = ''.join(nim_chars)
        avg_confidence = np.mean([d.confidence for d in digit_readings]) if digit_readings else 0.0

        return NIMReading(
            digits=digit_readings,
            nim_string=nim_string,
            is_valid=all_valid,
            has_ambiguous=has_ambiguous,
            confidence=float(avg_confidence)
        )
