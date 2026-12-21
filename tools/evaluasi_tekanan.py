"""Evaluate stress-test sheets; save evaluation_stress.json + summary."""
import sys, json, time
from pathlib import Path
import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder, ExamTemplate
from modules.alur_utama import OMRPipeline
from datetime import datetime, timezone

ASSETS = PROJECT / "report_assets"
OUTDIR = ASSETS / "sheets_stress"

base_tmpl = TemplateBuilder().import_from_json(ASSETS / "template_uts_pcd.json")

def make_template(n, key_map=None):
    labels = ["A", "B", "C", "D", "E"]
    key_map = key_map or {str(i): labels[(i - 1) % 5] for i in range(1, n + 1)}
    return ExamTemplate(id=f"t{n}", title="Ujian Tengah Semester Pengolahan Citra Digital",
                        num_questions=n, num_options=5, option_labels=labels,
                        answer_key=key_map, instructions="x",
                        created_at=datetime.now(timezone.utc).isoformat(), schema_version="1.0")

items = json.loads((ASSETS / "manifest_stress.json").read_text(encoding="utf-8"))
items += json.loads((ASSETS / "manifest_n.json").read_text(encoding="utf-8"))

rows = []
for item in items:
    tmpl = base_tmpl if item.get("num_questions", 20) == 20 and "answer_key" not in item else make_template(item["num_questions"], item.get("answer_key"))
    if "variable_n" in str(item.get("issue")) and item.get("answer_key"):
        tmpl = make_template(item["num_questions"], item["answer_key"])
    path = OUTDIR / item["file"]
    t0 = time.perf_counter()
    pipe = OMRPipeline(tmpl, fill_threshold=None)
    res = pipe.process(str(path), full_visualization=False)
    dt = time.perf_counter() - t0
    row = dict(file=item["file"], issue=item.get("issue"), level=item.get("level"),
               condition=item["condition"], num_questions=item["num_questions"],
               success=bool(res.success), time_s=round(dt, 3),
               stage=res.stage_reached, error=res.error_message)
    if res.success:
        gr = res.grading_result
        row.update(dict(correct=gr.correct, incorrect=gr.incorrect, blank=gr.blank,
                        multiple=gr.multiple, percentage=gr.percentage))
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
        row["q_accuracy"] = round(100 * sum(1 for x in per_q if x["ok"]) / max(1, len(per_q)), 2)
        row["n_read"] = len(per_q)
    rows.append(row)
    print(f"{item['file']:<48} succ={res.success} "
          f"qacc={row.get('q_accuracy','-')} nread={row.get('n_read','-')} t={dt:.2f}s {res.error_message[:60]}")

(ASSETS / "evaluation_stress.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

print("\n=== SUMMARY ===")
for issue in sorted(set(r["issue"] for r in rows)):
    sub = [r for r in rows if r["issue"] == issue]
    print(issue, "succ", sum(1 for r in sub if r["success"]), "/", len(sub))
    for r in sub:
        print("  ", r["file"], "success", r["success"], "qacc", r.get("q_accuracy"), "nread", r.get("n_read"), "counts_ok", r.get("counts_ok"))
