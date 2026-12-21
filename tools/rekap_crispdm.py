"""Rekap angka CRISP-DM dari berkas JSON hasil run nyata.

Membaca report_assets/*.json dan report_assets/crispdm/*.json lalu menulis
report_assets/crispdm/ringkasan_angka.json serta mencetak tabel Markdown.
Tidak menjalankan ulang pipeline dan tidak mengubah berkas masukan.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "report_assets"
OUT = ASSETS / "crispdm"
OLD = OUT / "baseline_lama"
CLASSES = ["terisi valid", "kosong", "ganda"]


def load(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def truth_class(v):
    if v is None:
        return "kosong"
    if isinstance(v, list):
        return "ganda"
    return "terisi valid"


def pred_class(status):
    if status == "blank":
        return "kosong"
    if status == "multiple":
        return "ganda"
    if status == "uncertain":
        return "ragu"
    return "terisi valid"


def class_metrics(cm, support):
    out = {}
    for c in CLASSES:
        tp = cm[c][c]
        fn = sum(cm[c][p] for p in cm[c] if p != c)
        fp = sum(cm[t][c] for t in cm if t != c)
        recall = tp / (tp + fn) * 100 if (tp + fn) else 0.0
        precision = tp / (tp + fp) * 100 if (tp + fp) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        out[c] = dict(support=tp + fn, recall=round(recall, 2), precision=round(precision, 2),
                      f1=round(f1, 2))
    valid = [out[c] for c in CLASSES]
    out["makro"] = dict(support=sum(m["support"] for m in valid),
                        recall=round(statistics.mean(m["recall"] for m in valid), 2),
                        precision=round(statistics.mean(m["precision"] for m in valid), 2),
                        f1=round(statistics.mean(m["f1"] for m in valid), 2))
    return out


def summarize_eval(rows, manifest):
    ok = [r for r in rows if r.get("success")]
    n = len(rows)
    times = [r["time_s"] for r in ok]
    total_q = sum(r.get("q_accuracy", 0) / 100 * 20 for r in ok)
    total_s = 20 * len(ok)
    cm = {c: {p: 0 for p in CLASSES} for c in CLASSES}
    uncertain = 0
    for r in ok:
        for q in r.get("per_question", []):
            t = truth_class(q.get("truth"))
            p = pred_class(q.get("status"))
            if p == "ragu":
                uncertain += 1
            else:
                cm[t][p] += 1
    per_cond = {}
    for c in sorted({r["condition"] for r in ok}):
        rs = [r for r in ok if r["condition"] == c]
        per_cond[c] = dict(n=len(rs), q_accuracy=round(statistics.mean(r["q_accuracy"] for r in rs), 2),
                           soal_benar=int(round(sum(r["q_accuracy"] for r in rs) / 100)),
                           total_soal=20 * len(rs),
                           counts_ok=sum(1 for r in rs if r.get("counts_ok")),
                           waktu_rata=round(statistics.mean(r["time_s"] for r in rs), 2))
    counts = Counter()
    for r in ok:
        for k in ("correct", "incorrect", "blank", "multiple", "uncertain"):
            counts[k] += r.get(k, 0)
    return dict(
        jumlah_lembar=n, berhasil=len(ok), soal_benar=int(round(total_q)), total_soal=total_s,
        akurasi_soal=round(100 * total_q / total_s, 2) if total_s else 0.0,
        status_agregat_ok=sum(1 for r in ok if r.get("counts_ok")),
        waktu_rata=round(statistics.mean(times), 2) if times else 0.0,
        waktu_median=round(statistics.median(times), 2) if times else 0.0,
        waktu_min=round(min(times), 2) if times else 0.0,
        waktu_maks=round(max(times), 2) if times else 0.0,
        per_kondisi=per_cond, jumlah_keputusan=dict(counts),
        metrik_kelas=class_metrics(cm, total_s),
        matriks_kebingungan=cm, ragu=uncertain,
        catatan_metrik=("Kelas 'ragu' (uncertain) dicatat terpisah dan tidak dihitung cocok "
                        "dengan kelas ground truth mana pun."),
    )


def summarize_ablation(data):
    out = {}
    for v in data:
        rows = v["rows"]
        ok = [r for r in rows if r.get("success")]
        per_cond = {}
        for c in sorted({r["condition"] for r in rows}):
            rs = [r for r in rows if r["condition"] == c and r.get("success")]
            per_cond[c] = round(statistics.mean(r["q_accuracy"] for r in rs), 2) if rs else 0.0
        total_q = sum(r.get("q_accuracy", 0) / 100 * 20 for r in ok)
        out[v["name"]] = dict(
            akurasi_soal=round(100 * total_q / (20 * len(rows)), 2) if rows else 0.0,
            soal_benar=int(round(total_q)), total_soal=20 * len(rows),
            waktu_rata=round(statistics.mean(r["time_s"] for r in rows), 2) if rows else 0.0,
            waktu_min=round(min(r["time_s"] for r in rows), 2) if rows else 0.0,
            waktu_maks=round(max(r["time_s"] for r in rows), 2) if rows else 0.0,
            per_kondisi=per_cond, berhasil=len(ok), jumlah_lembar=len(rows))
    return out


def summarize_stress(rows):
    issues = defaultdict(list)
    for r in rows:
        issues[r.get("issue")].append(r)
    out = {}
    for issue, rs in issues.items():
        levels = defaultdict(list)
        for r in rs:
            levels[str(r.get("level"))].append(r)
        lv = {}
        for lname, lrs in levels.items():
            ok = [r for r in lrs if r.get("success")]
            # Metrik akurasi OMR adalah q_accuracy (per_question.ok), bukan
            # field "correct" (skor jawaban peserta terhadap kunci).
            n_benar = sum(1 for r in ok for q in r.get("per_question", []) if q.get("ok"))
            n_total = sum(r.get("num_questions", 0) for r in ok)
            lv[lname] = dict(n=len(lrs), berhasil=len(ok),
                             benar=n_benar,
                             total=n_total,
                             qakurasi=round(100.0 * n_benar / n_total, 2) if n_total else (
                                 round(statistics.mean(r["q_accuracy"] for r in ok), 2) if ok and lrs[0].get("q_accuracy") is not None else None),
                             counts_ok=sum(1 for r in ok if r.get("counts_ok")),
                             tepat=sum(1 for r in ok if r.get("q_accuracy") == 100.0),
                             catatan_kondisi=sorted({r.get("condition") for r in lrs}))
        out[issue] = dict(n=len(rs), berhasil=sum(1 for r in rs if r.get("success")), level=lv)
    return out


def main():
    summary = dict(dibuat=datetime.now().isoformat(timespec="seconds"))
    ev = load(ASSETS / "evaluation.json")
    ev_old = load(OLD / "evaluation.json")
    man = load(ASSETS / "manifest.json")
    if ev:
        summary["evaluasi_utama"] = summarize_eval(ev, man)
    if ev_old:
        summary["evaluasi_utama_lama"] = summarize_eval(ev_old, man)
    abl = load(ASSETS / "ablation.json")
    if abl:
        summary["pembanding"] = summarize_ablation(abl)
    abl_old = load(OLD / "ablation.json")
    if abl_old:
        summary["pembanding_lama"] = summarize_ablation(abl_old)
    st = load(ASSETS / "evaluation_stress.json")
    if st:
        summary["tekanan"] = summarize_stress(st)
    rot = load(ASSETS / "rotation_360.json")
    if rot:
        summary["rotasi_360"] = dict(plain=rot["plain"], tilt_shadow=rot["tilt_shadow"])
    hold = load(OUT / "IV_4_hasil_holdout.json")
    if hold:
        summary["holdout"] = hold["summary"]
    fot = load(OUT / "V_5_evaluasi_foto_nyata.json")
    if fot:
        summary["foto_nyata"] = fot
    wkt = load(OUT / "VI_6_waktu_proses_aplikasi.json")
    if wkt:
        summary["waktu_aplikasi"] = wkt
    wake = load(OUT / "VI_6_demo_wake.json")
    if wake:
        summary["demo_cloud"] = wake
    (OUT / "ringkasan_angka.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
    print("saved", OUT / "ringkasan_angka.json")

    def show(name):
        v = summary.get(name)
        print(f"\n== {name} ==")
        print(json.dumps(v, indent=1, ensure_ascii=False)[:2600] if v is not None else "belum ada")

    for k in ("evaluasi_utama", "pembanding", "tekanan", "rotasi_360", "holdout",
              "waktu_aplikasi", "demo_cloud"):
        show(k)
    if "foto_nyata" in summary:
        print("\n== foto_nyata ==")
        for r in summary["foto_nyata"]:
            print(r["kode"], r["kondisi"], r["ukuran"], "succ", r["success"],
                  f"{r.get('correct','-')}/{r.get('incorrect','-')}/{r.get('blank','-')}/{r.get('multiple','-')}/{r.get('uncertain','-')}",
                  r.get("percentage"), "t", r["time_s"], r.get("error", "")[:40])


if __name__ == "__main__":
    main()
