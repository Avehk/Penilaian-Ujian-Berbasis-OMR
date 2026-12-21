"""Evaluasi semua foto nyata di foto_kertas dengan kunci default A-E berulang.

Menyimpan hasil netral (tanpa nama pribadi) ke report_assets/crispdm:
    V_5_evaluasi_foto_nyata.json
    V_5_evaluasi_foto_nyata.csv
Jalankan: python tools/evaluasi_foto_nyata.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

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
        except Exception as exc:
            dt = time.perf_counter() - t0
            row = dict(kode=kode, label=label, kondisi=kondisi, ukuran=f"{w}x{h}",
                       success=False, time_s=round(dt, 3), stage="error", error=str(exc))
        rows.append(row)
        print(f"{kode} {p.name:<44} succ={row['success']} pct={row.get('percentage','-')} "
              f"t={row['time_s']:.2f}s {row['error'][:60]}", flush=True)
    (OUT / "V_5_evaluasi_foto_nyata.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = ["kode", "label", "kondisi", "ukuran", "success", "time_s", "correct", "incorrect",
              "blank", "multiple", "uncertain", "percentage", "stage", "error"]
    with (OUT / "V_5_evaluasi_foto_nyata.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    ok = [r for r in rows if r["success"]]
    print(f"selesai: {len(ok)}/{len(rows)} berhasil; rata waktu {sum(r['time_s'] for r in ok)/max(1,len(ok)):.2f}s")


if __name__ == "__main__":
    main()
