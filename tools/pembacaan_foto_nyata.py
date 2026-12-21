"""Uji ulang pembacaan foto nyata yang tersedia untuk mengukur keberhasilan/gagal baca.

Tidak mengubah pipeline maupun ambang. Menyimpan artefak baru berawalan VII_1_
tanpa menimpa V_5_evaluasi_foto_nyata.json:
    VII_1_pembacaan_foto_nyata.json
    VII_1_pembacaan_foto_nyata.csv
    VII_1_per_soal_foto_nyata.csv
    VII_1_ringkasan_pembacaan_foto.json
    VII_1_ringkasan_pembacaan_foto.csv
    VII_1_persen_terbaca_per_foto.png

Jalankan: python tools/pembacaan_foto_nyata.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image, ImageOps

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder
from modules.alur_utama import OMRPipeline

OUT = PROJECT / "report_assets" / "crispdm"
FOTO = PROJECT / "foto_kertas"
LABELS = {
    "foto_01_normal.jpg": ("F01", "normal", "Foto uji 01 - lembar normal"),
    "foto_02_miring.jpg": ("F02", "miring", "Foto uji 02 - lembar miring"),
    "foto_03_samping_layar.jpg": ("F03", "samping layar", "Foto uji 03 - samping layar perangkat"),
    "foto_04_samping_gagal.jpg": ("F04", "samping gagal", "Foto uji 04 - samping gagal"),
    "foto_05_lembar_tersaji.png": ("F05", "lembar tersaji", "Foto uji 05 - lembar tersaji"),
    "foto_06_lembar_mtk.png": ("F06", "lembar mtk", "Foto uji 06 - lembar matakuliah lain"),
    "foto_07_peserta2301.jpg": ("F07", "lembar berbeda", "Foto uji 07 - lembar berbeda"),
    "foto_08_cond30_20261216.jpg": ("F08", "kondisi 30 derajat", "Foto uji 08 - kemiringan sedang"),
    "foto_09_cond30_20261218_pagi.jpg": ("F09", "kondisi 30 derajat", "Foto uji 09 - kemiringan sedang pagi"),
    "foto_10_cond30_20261218_siang.jpg": ("F10", "kondisi 30 derajat", "Foto uji 10 - kemiringan sedang siang"),
    "foto_11_cond30_20261218_sore.jpg": ("F11", "kondisi 30 derajat", "Foto uji 11 - kemiringan sedang sore"),
    "foto_12_cond30_20261219.jpg": ("F12", "kondisi 30 derajat", "Foto uji 12 - kemiringan sedang"),
    "foto_13_live_144443.jpg": ("F13", "tangkapan 1", "Foto uji 13 - tangkapan kamera 1"),
    "foto_14_live_144543.jpg": ("F14", "tangkapan 2", "Foto uji 14 - tangkapan kamera 2"),
    "foto_15_live_144746.jpg": ("F15", "tangkapan 3", "Foto uji 15 - tangkapan kamera 3"),
    "foto_16_peserta2313510.jpg": ("F16", "lembar berbeda", "Foto uji 16 - lembar berbeda"),
    "foto_17_baru_miring.jpg": ("F17", "baru miring", "Foto uji 17 - foto baru miring"),
    "foto_18_baru_terbalik.jpg": ("F18", "baru terbalik", "Foto uji 18 - foto baru terbalik"),
    "foto_19_baru_samping_1.jpg": ("F19", "baru samping", "Foto uji 19 - foto baru samping 1"),
    "foto_20_baru_samping_2.jpg": ("F20", "baru samping", "Foto uji 20 - foto baru samping 2"),
    "foto_21_baru_samping_3.jpg": ("F21", "baru samping", "Foto uji 21 - foto baru samping 3"),
}
GROUPS = [
    ("Normal", ["F01"]),
    ("Miring", ["F02"]),
    ("Samping", ["F03", "F04", "F19", "F20", "F21"]),
    ("Lembar tersaji/resolusi rendah", ["F05"]),
    ("Matakuliah/lembar berbeda", ["F06", "F07", "F16"]),
    ("Kondisi 30°", ["F08", "F09", "F10", "F11", "F12"]),
    ("Tangkapan kamera 640×360", ["F13", "F14", "F15"]),
    ("Baru — miring (F17)", ["F17"]),
    ("Baru — terbalik (F18)", ["F18"]),
    ("Baru — samping (F19–F21)", ["F19", "F20", "F21"]),
]
STATUS_LABEL = {
    "correct": "terbaca_sesuai_kunci",
    "incorrect": "terbaca_beda_kunci",
    "blank": "tidak_terbaca",
    "multiple": "terbaca_ganda",
    "uncertain": "ragu",
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tmpl = TemplateBuilder().import_from_dict({
        "id": "default", "title": "Ujian Tengah Semester Pengolahan Citra Digital",
        "num_questions": 20, "num_options": 5, "option_labels": ["A", "B", "C", "D", "E"],
        "answer_key": {str(i): "ABCDE"[i % 5] for i in range(1, 21)},
        "instructions": "Gunakan pensil 2B. Isi bulatan sepenuhnya.",
        "created_at": "2026-12-21T00:00:00+00:00",
        "schema_version": "1.0",
    })
    rows = []
    per_soal = []
    files = sorted([p for p in FOTO.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
    for p in files:
        kode, kondisi, label = LABELS.get(p.name, (f"F{len(rows)+1:02d}", "lainnya", f"Foto uji {len(rows)+1:02d}"))
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                w, h = im.size
        except Exception:
            w = h = 0
        t0 = time.perf_counter()
        try:
            res = OMRPipeline(tmpl, fill_threshold=None).process(str(p), full_visualization=False)
            dt = time.perf_counter() - t0
            row = dict(kode=kode, label=label, kondisi=kondisi, ukuran=f"{w}x{h}",
                       success=bool(res.success), time_s=round(dt, 3), stage=res.stage_reached,
                       error=res.error_message)
            if res.success:
                gr = res.grading_result
                row.update(dict(correct=gr.correct, incorrect=gr.incorrect, blank=gr.blank,
                                multiple=gr.multiple, uncertain=gr.uncertain, percentage=gr.percentage))
                per_q = []
                for qr in gr.question_results:
                    key_status = STATUS_LABEL.get(qr.status, qr.status)
                    pq = dict(
                        kode=kode, kondisi=kondisi, q=qr.question_num,
                        pred=qr.student_answer, status=qr.status, kelas_baca=key_status,
                        conf=round(float(qr.confidence), 3),
                        fills=[round(float(x), 3) for x in qr.fill_densities],
                    )
                    per_q.append(pq)
                    per_soal.append(pq)
                valid = gr.correct + gr.incorrect
                gagal = gr.blank + gr.multiple + gr.uncertain
                n = gr.total_questions or len(per_q) or 20
                row.update(dict(
                    per_question=per_q,
                    terbaca_valid=valid,
                    gagal_baca=gagal,
                    total_soal=n,
                    persen_terbaca=round(100.0 * valid / n, 2),
                    persen_gagal=round(100.0 * gagal / n, 2),
                    persen_tidak_terbaca=round(100.0 * gr.blank / n, 2),
                    persen_ganda=round(100.0 * gr.multiple / n, 2),
                    persen_ragu=round(100.0 * gr.uncertain / n, 2),
                ))
        except Exception as exc:
            dt = time.perf_counter() - t0
            row = dict(kode=kode, label=label, kondisi=kondisi, ukuran=f"{w}x{h}",
                       success=False, time_s=round(dt, 3), stage="error", error=str(exc))
        rows.append(row)
        print(f"{kode} {p.name:<44} succ={row['success']} terbaca={row.get('persen_terbaca','-')}% "
              f"gagal={row.get('persen_gagal','-')}% t={row['time_s']:.2f}s {row['error'][:60]}", flush=True)

    (OUT / "VII_1_pembacaan_foto_nyata.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = ["kode", "label", "kondisi", "ukuran", "success", "time_s",
              "correct", "incorrect", "blank", "multiple", "uncertain", "percentage",
              "terbaca_valid", "gagal_baca", "total_soal", "persen_terbaca", "persen_gagal",
              "persen_tidak_terbaca", "persen_ganda", "persen_ragu", "stage", "error"]
    with (OUT / "VII_1_pembacaan_foto_nyata.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    with (OUT / "VII_1_per_soal_foto_nyata.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["kode", "kondisi", "q", "pred", "status", "kelas_baca", "conf", "fills"])
        w.writeheader()
        for r in per_soal:
            w.writerow({**r, "fills": "|".join(f"{x:.3f}" for x in r["fills"])})

    by_kode = {r["kode"]: r for r in rows}
    summary = []
    for nama, kodes in GROUPS:
        grp = [by_kode[k] for k in kodes if k in by_kode and by_kode[k].get("success")]
        if not grp:
            continue
        hadir = [r["kode"] for r in grp]
        n_soal = sum(r["total_soal"] for r in grp)
        valid = sum(r["terbaca_valid"] for r in grp)
        sesuai = sum(r["correct"] for r in grp)
        beda = sum(r["incorrect"] for r in grp)
        blank = sum(r["blank"] for r in grp)
        ganda = sum(r["multiple"] for r in grp)
        ragu = sum(r["uncertain"] for r in grp)
        summary.append(dict(
            situasi=nama, jumlah_foto=len(grp), kode=",".join(hadir), total_soal=n_soal,
            terbaca_valid=valid, sesuai_kunci=sesuai, beda_kunci=beda,
            tidak_terbaca=blank, terbaca_ganda=ganda, ragu=ragu,
            gagal_baca=blank + ganda + ragu,
            persen_terbaca=round(100.0 * valid / max(1, n_soal), 2),
            persen_gagal=round(100.0 * (blank + ganda + ragu) / max(1, n_soal), 2),
            persen_sesuai_kunci=round(100.0 * sesuai / max(1, n_soal), 2),
            persen_beda_kunci=round(100.0 * beda / max(1, n_soal), 2),
        ))
    ok = [r for r in rows if r.get("success")]
    n_all = sum(r["total_soal"] for r in ok)
    v_all = sum(r["terbaca_valid"] for r in ok)
    total_summary = dict(
        jumlah_foto=len(rows), berhasil=len(ok), total_soal=n_all,
        terbaca_valid=v_all, sesuai_kunci=sum(r["correct"] for r in ok),
        beda_kunci=sum(r["incorrect"] for r in ok),
        tidak_terbaca=sum(r["blank"] for r in ok),
        terbaca_ganda=sum(r["multiple"] for r in ok),
        ragu=sum(r["uncertain"] for r in ok),
        persen_terbaca=round(100.0 * v_all / max(1, n_all), 2),
        persen_gagal=round(100.0 * (n_all - v_all) / max(1, n_all), 2),
        rata_waktu_s=round(sum(r["time_s"] for r in ok) / max(1, len(ok)), 2),
    )
    payload = dict(total=total_summary, per_situasi=summary)
    (OUT / "VII_1_ringkasan_pembacaan_foto.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    with (OUT / "VII_1_ringkasan_pembacaan_foto.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    # Grafik persentase terbaca/gagal per foto
    fig, ax = plt.subplots(figsize=(11.0, 6.2), dpi=160)
    kodes = [r["kode"] for r in ok]
    x = range(len(ok))
    sesuai = [100.0 * r["correct"] / r["total_soal"] for r in ok]
    beda = [100.0 * r["incorrect"] / r["total_soal"] for r in ok]
    blank = [100.0 * r["blank"] / r["total_soal"] for r in ok]
    ganda = [100.0 * r["multiple"] / r["total_soal"] for r in ok]
    ragu = [100.0 * r["uncertain"] / r["total_soal"] for r in ok]
    wbar = 0.68
    ax.bar(x, sesuai, wbar, label="Terbaca sesuai kunci default", color="#2E7D32")
    ax.bar(x, beda, wbar, bottom=sesuai, label="Terbaca berbeda dari kunci default", color="#1565C0")
    b1 = [a + b for a, b in zip(sesuai, beda)]
    ax.bar(x, blank, wbar, bottom=b1, label="Tidak terbaca (kosong)", color="#E53935")
    b2 = [a + b for a, b in zip(b1, blank)]
    ax.bar(x, ganda, wbar, bottom=b2, label="Terbaca ganda", color="#FB8C00")
    b3 = [a + b for a, b in zip(b2, ganda)]
    ax.bar(x, ragu, wbar, bottom=b3, label="Ragu", color="#8E24AA")
    ax.set_xticks(list(x))
    ax.set_xticklabels(kodes, fontsize=8, rotation=45)
    ax.set_ylim(0, 106)
    ax.set_ylabel("Persentase soal per foto (%)", fontsize=10)
    ax.set_title(f"Persentase keberhasilan dan kegagalan membaca isian per foto nyata ({len(ok)} foto, {n_all} soal)",
                 fontsize=11, fontweight="bold")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=3, fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "VII_1_persen_terbaca_per_foto.png", bbox_inches="tight")
    plt.close(fig)
    print("SELESAI", total_summary)


if __name__ == "__main__":
    main()
