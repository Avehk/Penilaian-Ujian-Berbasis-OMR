"""Uji hold-out: lembar sintetis baru (seed dan pola jawaban baru).

Menjalankan pipeline OMR dengan parameter apa adanya (tanpa perubahan algoritma
atau ambang) lalu menyimpan hasil, metrik kelas, dan matriks kebingungan ke
report_assets/crispdm. Jalankan:
    python tools/evaluasi_holdout.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder
from modules.cetak_pdf import PDFGenerator
from modules.alur_utama import OMRPipeline

ASSETS = PROJECT / "report_assets"
OUT = ASSETS / "crispdm"
SHEETS_OUT = OUT / "holdout_sheets"
SHEETS_OUT.mkdir(parents=True, exist_ok=True)

builder = TemplateBuilder()
tmpl = builder.import_from_json(ASSETS / "template_uts_pcd.json")
layout = PDFGenerator().get_layout_config(tmpl)
key = tmpl.answer_key
labels = tmpl.option_labels
PAGE_W, PAGE_H = 595.27, 841.89
clean = cv2.imread(str(ASSETS / "sheets" / "lembar_bersih_200dpi.png"), cv2.IMREAD_COLOR)
H, W = clean.shape[:2]
sx, sy = W / PAGE_W, H / PAGE_H


def to_img(px, py):
    return int(round(px * sx)), int(round((PAGE_H - py) * sy))


def pencil_fill(img, cx, cy, r, rng):
    rr = int(round(r * 0.84))
    x1, y1 = cx - rr - 2, cy - rr - 2
    x2, y2 = cx + rr + 3, cy + rr + 3
    roi = img[y1:y2, x1:x2].copy()
    if roi.size == 0:
        return img
    overlay = roi.copy()
    for _ in range(int(rr * 3.2)):
        ang = rng.uniform(0, 2 * np.pi)
        rad = rng.uniform(0, rr * 0.86)
        px = int(rr + 2 + rad * np.cos(ang)); py = int(rr + 2 + rad * np.sin(ang))
        qx = px + int(rng.integers(-3, 4)); qy = py + int(rng.integers(-3, 4))
        gray = int(rng.integers(38, 120))
        cv2.line(overlay, (px, py), (qx, qy), (gray, gray, gray), int(rng.integers(1, 3)), cv2.LINE_AA)
    for _ in range(max(4, int(rr * 0.45))):
        ang = rng.uniform(0, 2 * np.pi)
        rad = rng.uniform(0, rr * 0.85)
        px = int(rr + 2 + rad * np.cos(ang)); py = int(rr + 2 + rad * np.sin(ang))
        cv2.circle(overlay, (px, py), int(rng.integers(1, max(2, rr // 6))), (215, 215, 215), -1, cv2.LINE_AA)
    ang = np.linspace(0, 2 * np.pi, 64)
    mask = np.zeros(roi.shape[:2], np.uint8)
    cv2.fillPoly(mask, [np.stack([rr + 2 + rr * 0.86 * np.cos(ang),
                                  rr + 2 + rr * 0.86 * np.sin(ang)], axis=1).astype(np.int32)], 255)
    roi[mask > 0] = overlay[mask > 0]
    img[y1:y2, x1:x2] = roi
    return img


def make_sheet(answers, seed=0):
    rng = np.random.default_rng(seed)
    img = clean.copy()
    for q in range(1, tmpl.num_questions + 1):
        ans = answers.get(str(q))
        if ans is None:
            continue
        for lab in (ans if isinstance(ans, (list, tuple)) else [ans]):
            oi = labels.index(lab)
            cx, cy = to_img(*layout.question_bubble_coords[q][oi])
            r = layout.ans_bubble_radius * (sx + sy) / 2
            pencil_fill(img, cx, cy, r, rng)
    return img


def photo_effect(img, seed=0, angle=0.0, blur=0.0, brightness=1.0, noise=0.0,
                 jpeg=92, lowres=False, shadow=True, margin=0.16):
    rng = np.random.default_rng(seed)
    h, w = img.shape[:2]
    bg = int(205 + rng.integers(-8, 8))
    mw, mh = int(w * margin), int(h * margin)
    canvas = np.full((h + 2 * mh, w + 2 * mw, 3), bg, dtype=np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    jx = rng.uniform(0.008, 0.022) * w
    jy = rng.uniform(0.006, 0.018) * h
    dst = np.float32([
        [mw + rng.uniform(-jx, jx), mh + rng.uniform(-jy, jy)],
        [mw + w + rng.uniform(-jx, jx), mh + rng.uniform(-jy, jy)],
        [mw + w + rng.uniform(-jx, jx), mh + h + rng.uniform(-jy, jy)],
        [mw + rng.uniform(-jx, jx), mh + h + rng.uniform(-jy, jy)],
    ])
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(img, M, (canvas.shape[1], canvas.shape[0]),
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(bg, bg, bg))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), M, (canvas.shape[1], canvas.shape[0]))
    canvas[mask > 0] = warped[mask > 0]
    out = canvas
    if angle:
        ch, cw = out.shape[:2]
        Mrot = cv2.getRotationMatrix2D((cw / 2, ch / 2), angle, 1.0)
        out = cv2.warpAffine(out, Mrot, (cw, ch), borderMode=cv2.BORDER_REPLICATE)
    if shadow:
        yy, xx = np.mgrid[0:out.shape[0], 0:out.shape[1]].astype(np.float32)
        g = 1.0 - 0.18 * (xx / out.shape[1]) - 0.10 * (yy / out.shape[0])
        out = np.clip(out.astype(np.float32) * g[..., None], 0, 255).astype(np.uint8)
    if brightness != 1.0:
        out = np.clip(out.astype(np.float32) * brightness, 0, 255).astype(np.uint8)
    if blur > 0:
        k = int(blur * 4) | 1
        out = cv2.GaussianBlur(out, (k, k), blur)
    if noise > 0:
        n = rng.normal(0, noise, out.shape).astype(np.float32)
        out = np.clip(out.astype(np.float32) + n, 0, 255).astype(np.uint8)
    if lowres:
        target_w = 900
        out = cv2.resize(out, (target_w, int(out.shape[0] * target_w / out.shape[1])), interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg])
    return cv2.imdecode(enc, cv2.IMREAD_COLOR)


def wrong(ans, q, shift=1):
    correct = key[str(q)]
    idx = labels.index(correct)
    ans[str(q)] = labels[(idx + shift) % len(labels)]


# Pola jawaban hold-out baru (tidak sama dengan P1-P5 pada data utama).
participants = []
a = {str(q): key[str(q)] for q in range(1, 21)}
participants.append(("H1", a, 101))

a = {str(q): key[str(q)] for q in range(1, 21)}
for q in (2, 5, 9, 14, 19):
    wrong(a, q, 1)
a["7"] = None
a["16"] = [key["16"], labels[(labels.index(key["16"]) + 1) % 5]]
participants.append(("H2", a, 102))

a = {str(q): key[str(q)] for q in range(1, 21)}
for q in (4, 12):
    wrong(a, q, 2)
a["6"] = None
a["11"] = None
a["18"] = None
a["3"] = [key["3"], labels[(labels.index(key["3"]) + 2) % 5]]
a["10"] = [key["10"], labels[(labels.index(key["10"]) + 1) % 5]]
participants.append(("H3", a, 103))

a = {str(q): key[str(q)] for q in range(1, 21)}
for q in (1, 3, 8, 13, 17, 20):
    wrong(a, q, 3)
a["5"] = None
a["15"] = None
participants.append(("H4", a, 104))

a = {str(q): key[str(q)] for q in range(1, 21)}
for q in (6, 9):
    wrong(a, q, 1)
a["13"] = [key["13"], labels[(labels.index(key["13"]) + 3) % 5]]
participants.append(("H5", a, 105))

conditions = {
    "bersih": dict(),
    "miring_cahaya": dict(angle=2.2, brightness=0.92, shadow=True, jpeg=88),
    "buram_gelap": dict(blur=1.1, brightness=0.72, noise=5.0, jpeg=80),
    "foto_resolusi_rendah": dict(angle=-1.6, lowres=True, shadow=True, noise=3.0, jpeg=78),
}

# Manifest + simpan citra hold-out
manifest = []
for pid, answers, seed in participants:
    sheet = make_sheet(answers, seed=seed)
    for cname, copt in conditions.items():
        img = photo_effect(sheet, seed=seed * 17 + len(cname) * 3 + 211, **copt)
        name = f"holdout_{pid}_{cname}.jpg"
        cv2.imwrite(str(SHEETS_OUT / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        tc = ti = tb = tm = 0
        for q in range(1, tmpl.num_questions + 1):
            v = answers.get(str(q))
            if v is None:
                tb += 1
            elif isinstance(v, list):
                tm += 1
            elif v == key[str(q)]:
                tc += 1
            else:
                ti += 1
        manifest.append(dict(file=name, peserta=pid, condition=cname, answers=answers,
                             expected=dict(correct=tc, incorrect=ti, blank=tb, multiple=tm)))

(OUT / "IV_4_manifest_holdout.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"holdout sheets: {len(manifest)}")

CLASSES = ["terisi", "kosong", "ganda"]
def truth_class(v):
    if v is None: return "kosong"
    if isinstance(v, list): return "ganda"
    return "terisi"

def pred_class(status):
    if status == "blank": return "kosong"
    if status == "multiple": return "ganda"
    if status == "uncertain": return "ragu"
    return "terisi"

rows = []
per_q_rows = []
for item in manifest:
    path = SHEETS_OUT / item["file"]
    t0 = time.perf_counter()
    pipe = OMRPipeline(tmpl, fill_threshold=None)
    res = pipe.process(str(path), full_visualization=False)
    dt = time.perf_counter() - t0
    row = dict(file=item["file"], peserta=item["peserta"], condition=item["condition"],
               success=bool(res.success), time_s=round(dt, 3), stage=res.stage_reached,
               error=res.error_message)
    if res.success:
        gr = res.grading_result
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
            per_q_rows.append(dict(file=item["file"], peserta=item["peserta"], condition=item["condition"],
                                   q=qr.question_num, truth=truth, pred=qr.student_answer,
                                   status=qr.status, ok=int(ok), conf=round(qr.confidence, 3)))
        row.update(dict(correct=gr.correct, incorrect=gr.incorrect, blank=gr.blank,
                        multiple=gr.multiple, uncertain=gr.uncertain, percentage=gr.percentage,
                        per_question=per_q,
                        truth_counts=item["expected"],
                        counts_ok=(gr.correct, gr.incorrect, gr.blank, gr.multiple) ==
                                  (item["expected"]["correct"], item["expected"]["incorrect"],
                                   item["expected"]["blank"], item["expected"]["multiple"]),
                        q_accuracy=round(100 * sum(1 for x in per_q if x["ok"]) / len(per_q), 2)))
    rows.append(row)
    print(f"{item['file']:<44} succ={row['success']} qacc={row.get('q_accuracy','-')} "
          f"counts_ok={row.get('counts_ok','-')} t={row['time_s']:.2f}s {row['error'][:50]}", flush=True)

ok = [r for r in rows if r["success"]]
# Matriks kebingungan 3 kelas (prediksi uncertain dihitung salah untuk kedua kelas)
cm = {t: {p: 0 for p in CLASSES} for t in CLASSES}
for item, row in zip(manifest, rows):
    if not row["success"]:
        continue
    for qr in row["per_question"]:
        t = truth_class(item["answers"].get(str(qr["q"])))
        p = pred_class(qr["status"])
        if p in CLASSES:
            cm[t][p] += 1
metrics = {}
for c in CLASSES:
    tp = cm[c][c]
    fn = sum(cm[c][p] for p in CLASSES if p != c)
    fp = sum(cm[t][c] for t in CLASSES if t != c)
    recall = tp / (tp + fn) * 100 if (tp + fn) else 0.0
    precision = tp / (tp + fp) * 100 if (tp + fp) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    metrics[c] = dict(support=tp + fn, recall=round(recall, 2), precision=round(precision, 2), f1=round(f1, 2))
total_q = sum(r.get("q_accuracy", 0) / 100 * 20 for r in ok)
summary = dict(
    timestamp=datetime.now(timezone.utc).isoformat(),
    seed_baru=[p[2] for p in participants],
    pola_baru=[p[0] for p in participants],
    jumlah_lembar=len(rows), berhasil=len(ok),
    akurasi_soal=round(100 * total_q / (20 * len(ok)), 2) if ok else 0.0,
    soal_benar=int(round(total_q)), total_soal=20 * len(ok),
    status_agregat_ok=sum(1 for r in ok if r.get("counts_ok")),
    rata_waktu_s=round(float(np.mean([r["time_s"] for r in ok])), 2) if ok else 0.0,
    metrik_kelas=metrics, matriks_kebingungan=cm,
    ket=("Prediksi 'ragu' (uncertain) tidak dihitung cocok dengan kelas mana pun; "
         "akurasi soal memeriksa kecocokan keputusan per soal terhadap ground truth.")
)
payload = dict(summary=summary, rows=rows)
(OUT / "IV_4_hasil_holdout.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

with (OUT / "IV_4_holdout_per_soal.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["file", "peserta", "condition", "q", "truth", "pred", "status", "ok", "conf"])
    w.writeheader(); w.writerows(per_q_rows)

with (OUT / "IV_4_ringkasan_holdout.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["metrik", "nilai"])
    for k in ("jumlah_lembar", "berhasil", "akurasi_soal", "soal_benar", "total_soal", "status_agregat_ok", "rata_waktu_s"):
        w.writerow([k, summary[k]])
    for c, m in metrics.items():
        for k, v in m.items():
            w.writerow([f"{c}_{k}", v])

# Matriks kebingungan
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(5.2, 4.2), dpi=180)
    mat = np.array([[cm[t][p] for p in CLASSES] for t in CLASSES], dtype=int)
    im = ax.imshow(mat, cmap="Blues")
    ax.set_xticks(range(len(CLASSES)), CLASSES)
    ax.set_yticks(range(len(CLASSES)), CLASSES)
    ax.set_xlabel("Kelas prediksi")
    ax.set_ylabel("Kelas ground truth")
    ax.set_title("Matriks kebingungan hold-out (20 lembar, 400 soal)")
    for i in range(len(CLASSES)):
        for j in range(len(CLASSES)):
            ax.text(j, i, int(mat[i, j]), ha="center", va="center",
                    color="white" if mat[i, j] > mat.max() * 0.55 else "black", fontsize=12)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(OUT / "IV_4_matriks_kebingungan_holdout.png", bbox_inches="tight")
    plt.close(fig)
except Exception as exc:
    print("plot error", exc)

print("\n=== RINGKASAN HOLDOUT ===")
print(json.dumps(summary, indent=2, ensure_ascii=False))
