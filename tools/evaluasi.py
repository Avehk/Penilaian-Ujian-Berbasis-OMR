"""Run OMR pipeline on synthetic sheets, compute metrics, save stage figures."""
import sys, json, time
from pathlib import Path
import numpy as np
import cv2

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder
from modules.alur_utama import OMRPipeline
from modules.tahap_06_visualisasi import Visualizer

ASSETS = PROJECT / "report_assets"
SHEETS = ASSETS / "sheets"
VIZ = ASSETS / "viz"
VIZ.mkdir(exist_ok=True)
vizr = Visualizer()

tmpl = TemplateBuilder().import_from_json(ASSETS / "template_uts_pcd.json")
manifest = json.loads((ASSETS / "manifest.json").read_text(encoding="utf-8"))

rows = []
for item in manifest:
    path = SHEETS / item["file"]
    t0 = time.perf_counter()
    pipe = OMRPipeline(tmpl, fill_threshold=None)
    res = pipe.process(str(path), full_visualization=False)
    dt = time.perf_counter() - t0
    row = dict(file=item["file"], condition=item["condition"],
               success=bool(res.success), time_s=round(dt, 3),
               stage=res.stage_reached, error=res.error_message)
    if res.success:
        gr = res.grading_result
        row.update(dict(
            correct=gr.correct, incorrect=gr.incorrect, blank=gr.blank,
            multiple=gr.multiple, uncertain=gr.uncertain,
            percentage=gr.percentage,
            expected=None,
            counts_ok=None,
        ))
        per_q = []
        for qr in gr.question_results:
            truth = item["answers"].get(str(qr.question_num))
            if truth is None:
                ok = qr.status == "blank"
            elif isinstance(truth, list):
                ok = qr.status == "multiple"
            else:
                ok = qr.student_answer == truth
            per_q.append(dict(q=qr.question_num, truth=truth, pred=qr.student_answer,
                              status=qr.status, ok=bool(ok), conf=round(qr.confidence, 3),
                              fills=[round(float(x), 3) for x in qr.fill_densities]))
        row["per_question"] = per_q
        key = tmpl.answer_key
        tc = ti = tb = tm = 0
        for q in range(1, tmpl.num_questions + 1):
            v = item["answers"].get(str(q))
            if v is None:
                tb += 1
            elif isinstance(v, list):
                tm += 1
            elif v == key[str(q)]:
                tc += 1
            else:
                ti += 1
        row["truth_counts"] = dict(correct=tc, incorrect=ti, blank=tb, multiple=tm)
        row["counts_ok"] = (gr.correct, gr.incorrect, gr.blank, gr.multiple) == (tc, ti, tb, tm)
        row["q_accuracy"] = round(100 * sum(1 for x in per_q if x["ok"]) / len(per_q), 2)
    rows.append(row)
    print(f"{item['file']:<48} success={res.success} "
          f"qacc={row.get('q_accuracy','-')} counts_ok={row.get('counts_ok','-')} t={dt:.2f}s {res.error_message}")

(ASSETS / "evaluation.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

# --- save stage visualisations for a representative sheet ---
for fname, tag in [("peserta_2307801_miring_cahaya.jpg", "miring"),
                   ("peserta_2313510_bersih.jpg", "bersih"),
                   ("peserta_2307801_foto_resolusi_rendah.jpg", "lowres")]:
    pipe = OMRPipeline(tmpl, fill_threshold=None)
    res = pipe.process(str(SHEETS / fname), full_visualization=True)
    print("viz", fname, res.success, res.stage_reached)
    if not res.success:
        continue
    stages = {
        "01_original": res.original,
        "02_grayscale": res.gray,
        "03_blur": res.blurred,
        "04_edges": res.edges,
        "05_contours": res.contours_img,
        "06_paper": res.paper_detected_img,
        "07_warped": res.warped_color if res.warped_color is not None else res.warped,
        "08_threshold": res.threshold_img,
        "09_grid": res.bubble_grid_img,
        "10_annotated": res.annotated,
    }
    for name, img in stages.items():
        if img is None:
            continue
        if len(img.shape) == 2:
            out = img
        else:
            out = img
        cv2.imwrite(str(VIZ / f"{tag}_{name}.png"), out)
    (VIZ / f"{tag}_summary.json").write_text(json.dumps(res.grading_result.__dict__, default=str, indent=2), encoding="utf-8")

# --- summary ---
ok = [r for r in rows if r["success"]]
print("\n=== SUMMARY ===")
print("success", len(ok), "/", len(rows))
print("counts ok", sum(1 for r in ok if r.get("counts_ok")), "/", len(ok))
print("mean q accuracy", round(float(np.mean([r["q_accuracy"] for r in ok])), 2))
print("mean time", round(float(np.mean([r["time_s"] for r in ok])), 2))
for cond in sorted(set(r["condition"] for r in rows)):
    sub = [r for r in rows if r["condition"] == cond]
    print(cond, "succ", sum(1 for r in sub if r["success"]), "qacc",
          round(float(np.mean([r.get("q_accuracy", 0) for r in sub])), 2))
