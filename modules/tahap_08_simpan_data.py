"""
File-based storage module. No database required.
Supports both local persistent storage and ephemeral cloud sessions.
"""
import json
import csv
import shutil
import uuid
import logging
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Dict, Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent.parent / 'data'
TEMPLATES_DIR = BASE_DIR / 'templates'
RESULTS_DIR = BASE_DIR / 'results'
SCANS_DIR = BASE_DIR / 'scans'
EXPORTS_DIR = BASE_DIR / 'exports'


def ensure_dirs():
    """Create all required data directories."""
    for d in [TEMPLATES_DIR, RESULTS_DIR, SCANS_DIR, EXPORTS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


class StorageManager:
    def __init__(self):
        ensure_dirs()

    # --- Template storage ---

    def save_template(self, template_dict: dict) -> str:
        """Save template as JSON. Returns filepath."""
        tid = template_dict.get('id', str(uuid.uuid4())[:8])
        fname = f"template_{tid}.json"
        fpath = TEMPLATES_DIR / fname
        with open(fpath, 'w', encoding='utf-8') as f:
            json.dump(template_dict, f, indent=2, ensure_ascii=False)
        logger.info(f"Template saved: {fpath}")
        return str(fpath)

    def load_template(self, filepath: str) -> Optional[dict]:
        """Load a template from JSON file."""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load template {filepath}: {e}")
            return None

    def list_templates(self) -> List[dict]:
        """List all saved templates."""
        templates = []
        for fpath in TEMPLATES_DIR.glob('template_*.json'):
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    data['_filepath'] = str(fpath)
                    templates.append(data)
            except Exception as e:
                logger.warning(f"Could not read template {fpath}: {e}")
        return templates

    def delete_template(self, filepath: str) -> bool:
        """Delete a template file."""
        try:
            Path(filepath).unlink()
            return True
        except Exception as e:
            logger.error(f"Failed to delete template: {e}")
            return False

    # --- Result storage ---

    def save_result(self, result_dict: dict) -> str:
        """Save grading result as JSON. Returns filepath."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        fname = f"result_{timestamp}.json"
        fpath = RESULTS_DIR / fname
        with open(fpath, 'w', encoding='utf-8') as f:
            json.dump(result_dict, f, indent=2, ensure_ascii=False, default=str)
        logger.info(f"Result saved: {fpath}")
        return str(fpath)

    def load_all_results(self) -> List[dict]:
        """Load all saved results."""
        results = []
        for fpath in sorted(RESULTS_DIR.glob('result_*.json'), reverse=True):
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    data['_filepath'] = str(fpath)
                    results.append(data)
            except Exception as e:
                logger.warning(f"Could not read result {fpath}: {e}")
        return results

    def save_scan_image(self, image_bytes: bytes, original_name: str) -> str:
        """Save uploaded scan image. Returns filepath."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        safe_name = f"scan_{timestamp}_{Path(original_name).stem[:20]}{Path(original_name).suffix}"
        fpath = SCANS_DIR / safe_name
        with open(fpath, 'wb') as f:
            f.write(image_bytes)
        return str(fpath)

    def save_annotated_image(self, image_bytes: bytes, label: str = 'scan') -> str:
        """Save annotated result image."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        safe = ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in label)[:20] or 'scan'
        fname = f"annotated_{safe}_{timestamp}.png"
        fpath = EXPORTS_DIR / fname
        with open(fpath, 'wb') as f:
            f.write(image_bytes)
        return str(fpath)

    def save_stage_images(self, images: dict, label: str = 'scan') -> str:
        """Save stage images in one folder using sequential Indonesian names."""
        if not images:
            return ''
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        safe = ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in label)[:20] or 'scan'
        folder = SCANS_DIR / f"tahap_{timestamp}_{safe}"
        folder.mkdir(parents=True, exist_ok=True)
        order = [
            ("original", "tahap_01_gambar_asli.png"),
            ("gray", "tahap_02_grayscale.png"),
            ("blur", "tahap_03_blur.png"),
            ("threshold", "tahap_04_ambang_biner.png"),
            ("edges", "tahap_05_tepi_canny.png"),
            ("contours", "tahap_06_kontur.png"),
            ("paper", "tahap_07_kertas_terdeteksi.png"),
            ("warped", "tahap_08_koreksi_miring.png"),
            ("grid", "tahap_09_grid_bulatan.png"),
            ("annotated", "tahap_10_anotasi.png"),
        ]
        for key, filename in order:
            data = images.get(key)
            if data:
                (folder / filename).write_bytes(data)
        return str(folder)

    def export_csv(self, results: List[dict], filename: str = None) -> bytes:
        """Export results list to CSV bytes."""
        import io
        if not results:
            return b''
        output = io.StringIO()
        fieldnames = [
            'source_file', 'exam_title', 'correct', 'incorrect', 'blank',
            'multiple', 'uncertain', 'score', 'percentage', 'processing_status'
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(results)
        return output.getvalue().encode('utf-8')

    def export_json(self, data: Any) -> bytes:
        """Export data as JSON bytes."""
        return json.dumps(data, indent=2, ensure_ascii=False, default=str).encode('utf-8')

    def clear_session_data(self):
        """Clear temporary scan files. Used for session cleanup."""
        for fpath in SCANS_DIR.glob('scan_*'):
            try:
                fpath.unlink()
            except Exception:
                pass

    def get_session_summary(self) -> dict:
        """Get summary of current session data."""
        results = self.load_all_results()
        return {
            'total_processed': len(results),
            'successful': sum(1 for r in results if r.get('processing_status') == 'success'),
            'failed': sum(1 for r in results if r.get('processing_status') == 'failed'),
            'needs_review': sum(
                1 for r in results
                if r.get('uncertain', 0) > 0 or r.get('multiple', 0) > 0
            )
        }
