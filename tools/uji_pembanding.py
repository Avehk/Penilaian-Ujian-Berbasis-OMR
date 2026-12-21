"""Ablation: global threshold vs adaptive, and without illumination normalization/CLAHE."""
import sys, json, time
from pathlib import Path

import cv2
import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from modules.buat_template import TemplateBuilder
from modules.alur_utama import OMRPipeline
from modules.tahap_01_proses_gambar import ImagePreprocessor

ASSETS = PROJECT / "report_assets"
SHEETS = ASSETS / "sheets"
OUT = ASSETS / "ablation.json"

tmpl = TemplateBuilder().import_from_json(ASSETS / "template_uts_pcd.json")
manifest = json.loads((ASSETS / "manifest.json").read_text(encoding="utf-8"))

ORIG_ENHANCE = ImagePreprocessor._enhance_for_marks
ORIG_WARP_ENHANCE = OMRPipeline._enhance_warped_gray


def no_enhance(self, gray):
    return gray.copy()


def warp_blur_only(self, gray, large_shadow=False):
    return cv2.bilateralFilter(gray, 5, 35, 35)


def run_variant(name, fill_threshold=None, disable_norm=False):
    if disable_norm:
        ImagePreprocessor._enhance_for_marks = no_enhance
        OMRPipeline._enhance_warped_gray = warp_blur_only
    else:
        ImagePreprocessor._enhance_for_marks = ORIG_ENHANCE
        OMRPipeline._enhance_warped_gray = ORIG_WARP_ENHANCE

    rows = []
    for item in manifest:
        pipe = OMRPipeline(tmpl, fill_threshold=fill_threshold)
        t0 = time.perf_counter()
        res = pipe.process(str(SHEETS / item["file"]), full_visualization=False)
        dt = time.perf_counter() - t0
        row = {"file": item["file"], "condition": item["condition"], "success": bool(res.success),
               "time_s": round(dt, 3)}
        if res.success:
            gr = res.grading_result
            row.update({"correct": gr.correct, "incorrect": gr.incorrect,
                        "blank": gr.blank, "multiple": gr.multiple,
                        "percentage": gr.percentage})
            per_q = []
            for qr in gr.question_results:
                truth = item["answers"].get(str(qr.question_num))
                if truth is None:
                    ok = qr.status == "blank"
                elif isinstance(truth, list):
                    ok = qr.status == "multiple"
                else:
                    ok = qr.student_answer == truth
                per_q.append({"q": qr.question_num, "ok": bool(ok)})
            row["q_accuracy"] = round(100 * sum(1 for x in per_q if x["ok"]) / len(per_q), 2)
            row["errors"] = [x["q"] for x in per_q if not x["ok"]]
        rows.append(row)
        print(f"[{name}] {item['file']:<44} qacc={row.get('q_accuracy','-')} "
              f"t={dt:.2f} err={row.get('errors')}", flush=True)
    data = {"name": name, "rows": rows,
            "mean_qacc": round(float(np.mean([r.get("q_accuracy", 0) for r in rows if r["success"]])), 2),
            "mean_time": round(float(np.mean([r["time_s"] for r in rows])), 2)}
    print("RESULT", name, data["mean_qacc"], data["mean_time"], flush=True)
    return data


results = []
results.append(run_variant("threshold_global", fill_threshold=0.14))
results.append(run_variant("no_normalization", fill_threshold=None, disable_norm=True))
OUT.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
print("SAVED", OUT)
