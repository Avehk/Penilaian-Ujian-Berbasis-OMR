"""
image_preprocessing.py - Image loading, quality checking, and preprocessing
pipeline for the OMR Exam Generator & Auto Grading System.

Designed to be robust to real-world phone photos/scans: small resolution,
uneven lighting, shadows, blur, and faint pencil marks.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple, Union

import cv2
import numpy as np
from PIL import Image, ImageOps

from modules.config import (
    BLUR_LAPLACIAN_THRESHOLD,
    BRIGHTNESS_DARK_THRESHOLD,
    MIN_IMAGE_HEIGHT,
    MIN_IMAGE_WIDTH,
)


@dataclass
class PreprocessingResult:
    original: np.ndarray
    gray: np.ndarray
    blurred: np.ndarray
    edges: np.ndarray
    threshold: np.ndarray  # binary for bubble analysis (ink -> 255, bg -> 0)
    intermediate_images: Dict[str, np.ndarray] = field(default_factory=dict)
    # enhanced grayscale used for detection/warp when helpful
    enhanced_gray: Optional[np.ndarray] = None


class ImagePreprocessor:
    """
    Robust preprocessing: auto-upscale, contrast enhancement (CLAHE),
    denoise, illumination normalization, and multiple threshold variants.
    """

    # Target minimum dimension for reliable OMR (upscale small images)
    TARGET_MIN_DIM = 1600
    TARGET_MAX_DIM = 2600

    @staticmethod
    def _decode_image(raw: bytes, name: str = "gambar") -> np.ndarray:
        """Decode with EXIF orientation applied, then fall back to OpenCV."""
        header = raw[:16].lower()
        if b"ftypheic" in header or b"ftypheix" in header or b"ftypmif1" in header:
            raise ValueError(
                "Format HEIC/HEIF dari iPhone tidak didukung. "
                "Simpan foto sebagai JPG terlebih dahulu."
            )
        try:
            with Image.open(io.BytesIO(raw)) as pil:
                pil = ImageOps.exif_transpose(pil)
                if pil.mode in ("RGBA", "LA") or (
                    pil.mode == "P" and "transparency" in pil.info
                ):
                    white_bg = Image.new("RGB", pil.size, (255, 255, 255))
                    rgba = pil.convert("RGBA")
                    white_bg.paste(rgba, mask=rgba.split()[-1])
                    pil = white_bg
                elif pil.mode not in ("RGB", "L"):
                    pil = pil.convert("RGB")
                arr = np.asarray(pil)
                if arr.ndim == 2:
                    return arr.copy()
                return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        except Exception:
            arr = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None:
                img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
            if img is None:
                raise ValueError(
                    f"{name} tidak dapat dibaca. Gunakan JPG, PNG, atau WEBP."
                )
            return img

    def load_image(self, source: Union[str, Path, bytes, np.ndarray]) -> np.ndarray:
        if isinstance(source, np.ndarray):
            if source.size == 0:
                raise ValueError("Provided NumPy array is empty.")
            if source.ndim not in (2, 3):
                raise ValueError(f"Unsupported image shape {source.shape}.")
            if source.ndim == 3 and source.shape[2] == 4:
                source = cv2.cvtColor(source, cv2.COLOR_BGRA2BGR)
            return source.copy()

        if isinstance(source, (str, Path)):
            path = Path(source)
            if not path.exists():
                raise FileNotFoundError(f"Image file not found: {path}")
            return self._decode_image(path.read_bytes(), path.name)

        if isinstance(source, (bytes, bytearray)):
            return self._decode_image(bytes(source))

        raise TypeError(f"Unsupported source type: {type(source).__name__}.")

    def validate_image(self, image: np.ndarray) -> Tuple[bool, str]:
        if not isinstance(image, np.ndarray):
            return False, "Image must be a NumPy array."
        if image.size == 0:
            return False, "Image array is empty."
        if image.ndim not in (2, 3):
            return False, f"Image must be 2-D or 3-D, got {image.ndim}-D."
        if image.dtype != np.uint8:
            try:
                image = image.astype(np.uint8)
            except Exception:
                return False, f"Unsupported dtype: {image.dtype}."
        h, w = image.shape[:2]
        # allow small images (we upscale), but reject tiny garbage
        if h < 120 or w < 120:
            return False, f"Image too small ({w}×{h})."
        return True, ""

    def check_image_quality(self, image: np.ndarray) -> dict:
        gray = self._to_grayscale(image)
        h, w = gray.shape[:2]
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(gray.mean())
        # consider "small for OMR" before upscale context; we upscale so be gentle
        is_small = max(h, w) < 900
        is_blurry = blur_score < BLUR_LAPLACIAN_THRESHOLD
        is_dark = brightness < BRIGHTNESS_DARK_THRESHOLD
        is_bright = brightness > 230
        warnings = []
        if is_small:
            warnings.append(f"Resolusi rendah ({w}×{h}); sistem akan mencoba upscale otomatis.")
        if is_blurry:
            warnings.append(f"Gambar tampak blur (skor {blur_score:.0f}); hasil bisa kurang akurat.")
        if is_dark:
            warnings.append(f"Pencahayaan gelap (brightness {brightness:.0f}).")
        if is_bright:
            warnings.append("Pencahayaan sangat terang/overexposed; hindari glare.")
        return {
            "is_blurry": is_blurry,
            "is_dark": is_dark,
            "is_small": is_small,
            "blur_score": blur_score,
            "brightness": brightness,
            "resolution": (w, h),
            "warnings": warnings,
        }

    # -------------------- robust helpers --------------------
    def upscale_if_needed(self, image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        mn, mx = min(h, w), max(h, w)
        scale = 1.0
        if mn < self.TARGET_MIN_DIM:
            scale = self.TARGET_MIN_DIM / float(mn)
        # Phone photos can be very large: keep processing bounded.
        if mx * scale > self.TARGET_MAX_DIM:
            scale = self.TARGET_MAX_DIM / float(mx)
        if abs(scale - 1.0) < 0.05:
            return image.copy()
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        return cv2.resize(image, (new_w, new_h), interpolation=interp)

    def _normalize_illumination(self, gray: np.ndarray) -> np.ndarray:
        """Reduce shadows/uneven lighting without eroding bubbles or corner markers."""
        h, w = gray.shape[:2]
        # Estimate background at 1/4 scale so effective kernel (~124px) exceeds
        # filled bubble diameter (~51px) and corner marker size (~80px).
        small_w = max(32, w // 4)
        small_h = max(32, h // 4)
        small = cv2.resize(gray, (small_w, small_h), interpolation=cv2.INTER_AREA)
        bg_small = cv2.medianBlur(small, 31)
        bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        bg = np.clip(bg, 1, 255)
        norm = cv2.divide(gray, bg, scale=255)
        return np.clip(norm, 0, 255).astype(np.uint8)

    def _enhance_for_marks(self, gray: np.ndarray) -> np.ndarray:
        """Make pencil/pen marks and printed bubbles clearer."""
        g = self._normalize_illumination(gray)
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        g = clahe.apply(g)
        # gentle denoise preserving edges
        g = cv2.bilateralFilter(g, 7, 40, 40)
        return g

    # -------------------- pipeline --------------------
    def preprocess(self, image: np.ndarray) -> PreprocessingResult:
        ok, msg = self.validate_image(image)
        if not ok:
            raise ValueError(f"Cannot preprocess image: {msg}")

        original = self.upscale_if_needed(image)
        if original.dtype != np.uint8:
            original = np.clip(original, 0, 255).astype(np.uint8)

        gray = self._to_grayscale(original)

        # Jalur 1 (Deteksi kertas & marker): pertahankan kontras kertas vs latar
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = self._apply_canny(blurred)

        # Jalur 2 (Deteksi isian bulatan): normalisasi bayangan & tingkatkan kontras tinta
        enhanced = self._enhance_for_marks(gray)
        denoised = cv2.fastNlMeansDenoising(
            enhanced, h=7, templateWindowSize=7, searchWindowSize=21
        )

        # OTSU (ink -> 255)
        _, thresh_otsu = cv2.threshold(
            denoised, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
        )
        # Adaptive (handles uneven lighting)
        thresh_adapt = cv2.adaptiveThreshold(
            denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 8
        )
        # combine to stabilize
        thresh = cv2.bitwise_or(thresh_otsu, thresh_adapt)
        # clean small noise
        k = np.ones((2, 2), np.uint8)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, k, iterations=1)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, k, iterations=1)

        return PreprocessingResult(
            original=original,
            gray=gray,
            blurred=blurred,
            edges=edges,
            threshold=thresh,
            enhanced_gray=enhanced,
            intermediate_images={
                "denoised": denoised,
                "enhanced": enhanced,
                "thresh_otsu": thresh_otsu,
                "thresh_adaptive": thresh_adapt,
            },
        )

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        if image.ndim == 2:
            return image.copy()
        if image.ndim == 3 and image.shape[2] == 1:
            return image[:, :, 0].copy()
        if image.ndim == 3 and image.shape[2] == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    def _apply_gaussian_blur(self, image: np.ndarray, kernel_size: int = 5) -> np.ndarray:
        if kernel_size % 2 == 0:
            kernel_size += 1
        return cv2.GaussianBlur(image, (kernel_size, kernel_size), 0)

    def _apply_canny(self, image: np.ndarray) -> np.ndarray:
        med = float(np.median(image))
        lower = int(min(80, max(15, 0.33 * med)))
        upper = int(min(180, max(lower + 30, 0.85 * med)))
        edges = cv2.Canny(image, lower, upper)
        # strengthen for faint sheets
        edges = cv2.dilate(edges, np.ones((2, 2), np.uint8), iterations=1)
        return edges

    def _apply_threshold(self, image: np.ndarray) -> np.ndarray:
        _, binary = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        return binary

    def _reduce_noise(self, image: np.ndarray) -> np.ndarray:
        return cv2.fastNlMeansDenoising(image, h=10, templateWindowSize=7, searchWindowSize=21)

    def normalize_orientation(self, image: np.ndarray) -> np.ndarray:
        # keep simple; main alignment handled by marker/paper detection
        return image.copy()