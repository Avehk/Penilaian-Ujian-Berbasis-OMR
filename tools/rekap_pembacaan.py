"""Rekap keberhasilan/kegagalan membaca isian acak dari artefak run nyata.

Skrip ini TIDAK menjalankan ulang OMR dan TIDAK mengubah artefak lama. Sumber:
  - V_1_evaluasi_utama.json        (20 lembar; 400 soal; per_question.ok)
  - IV_4_hasil_holdout.json        (20 lembar; 400 soal; per_question.ok)
  - V_3_evaluasi_tekanan.json      (38 lembar; 1116 soal; per_question.ok)
  - V_4_rotasi_360.json            (48 sudut; 960 soal)
  - V_2_ablation.json              (2 konfigurasi x 400 soal)
  - VII_1_sudut_perspektif.json    (salinan artefak uji sudut; 43 kombinasi)
  - VII_1_pembacaan_foto_nyata.json + VII_1_ringkasan_pembacaan_foto.json
                                   (run ulang foto nyata yang tersedia dengan per_question)

Keluaran baru:
  - VII_ringkasan_pembacaan.json
  - VII_ringkasan_pembacaan.csv
  - VII_ringkasan_pembacaan.md

Jalankan: python tools/rekap_pembacaan.py
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
A = ROOT / "report_assets" / "crispdm"

COND_LABEL = {
    "bersih": "Bersih",
    "miring_cahaya": "Miring + cahaya",
    "burem_gelap": "Buram + gelap",
    "foto_resolusi_rendah": "Resolusi rendah",
}
COND_ORDER = ["bersih", "miring_cahaya", "burem_gelap", "foto_resolusi_rendah"]


def norm_cond(c):
    return "burem_gelap" if c in ("buram_gelap", "burem_gelap") else c
ISSUE_LABEL = {
    "faint": "Isian tipis (faint)",
    "erase": "Bekas hapusan (erase)",
    "scribble": "Coretan opsi lain (scribble)",
    "marker": "Marker / tepi",
    "variable_n": "Variasi jumlah soal (N)",
}
LEVEL_LABEL = {
    "L1_ringan": "L1 ringan",
    "L2_sedang": "L2 sedang",
    "L3_sangat_tipis": "L3 sangat tipis",
    "E1_bersih": "E1 bersih",
    "E2_sedang": "E2 sedang",
    "E3_ringan": "E3 ringan",
    "S1_ringan": "S1 ringan",
    "S2_sedang": "S2 sedang",
    "S3_tebal": "S3 tebal",
    "M_occlude_tl_bersih": "Tutup kiri atas, bersih",
    "M_occlude_tl_miring_cahaya": "Tutup kiri atas, miring + cahaya",
    "M_crop_right_bersih": "Potong tepi kanan, bersih",
    "M_crop_right_miring_cahaya": "Potong tepi kanan, miring + cahaya",
}


def pct(part, total):
    return round(100.0 * part / total, 2) if total else None


def load(name):
    return json.loads((A / name).read_text(encoding="utf-8"))


def classify_questions(rows):
    """Hitung outcome relatif kunci default dan keberhasilan baca vs ground truth."""
    c = Counter()
    total = 0
    for r in rows:
        for q in r.get("per_question", []):
            total += 1
            st = q.get("status")
            ok = bool(q.get("ok"))
            if st == "correct":
                c["cocok_kunci"] += 1
            elif st == "incorrect":
                c["beda_kunci"] += 1
            elif st == "blank":
                c["tidak_terbaca"] += 1
            elif st == "multiple":
                c["terbaca_ganda"] += 1
            elif st == "uncertain":
                c["ragu"] += 1
            if ok:
                c["sesuai_isian"] += 1
            else:
                c["gagal"] += 1
                if st in ("correct", "incorrect"):
                    c["gagal_berbeda"] += 1
                elif st == "blank":
                    c["gagal_tidak_terbaca"] += 1
                elif st == "multiple":
                    c["gagal_terbaca_ganda"] += 1
                elif st == "uncertain":
                    c["gagal_ragu"] += 1
                else:
                    c["gagal_lain"] += 1
    out = dict(
        target_soal=total,
        sesuai_isian=c["sesuai_isian"],
        persen_sesuai=pct(c["sesuai_isian"], total),
        gagal_baca=c["gagal"],
        persen_gagal=pct(c["gagal"], total),
        gagal_berbeda=c["gagal_berbeda"],
        gagal_tidak_terbaca=c["gagal_tidak_terbaca"],
        gagal_terbaca_ganda=c["gagal_terbaca_ganda"],
        gagal_ragu=c["gagal_ragu"],
        gagal_lain=c["gagal_lain"],
        cocok_kunci_default=c["cocok_kunci"],
        persen_cocok_kunci_default=pct(c["cocok_kunci"], total),
        berbeda_kunci_default=c["beda_kunci"],
        persen_berbeda_kunci_default=pct(c["beda_kunci"], total),
        tidak_terbaca=c["tidak_terbaca"],
        persen_tidak_terbaca=pct(c["tidak_terbaca"], total),
        terbaca_ganda=c["terbaca_ganda"],
        persen_terbaca_ganda=pct(c["terbaca_ganda"], total),
        ragu=c["ragu"],
        persen_ragu=pct(c["ragu"], total),
        dasar_penilaian="pola isian acak (ground truth per soal)",
    )
    assert (out["sesuai_isian"] + out["gagal_baca"] == total), out
    assert (out["gagal_berbeda"] + out["gagal_tidak_terbaca"] +
            out["gagal_terbaca_ganda"] + out["gagal_ragu"] +
            out["gagal_lain"] == out["gagal_baca"]), out
    return out


def main():
    utama_rows = load("V_1_evaluasi_utama.json")
    holdout = load("IV_4_hasil_holdout.json")
    holdout_rows = holdout["rows"]
    stress_rows = load("V_3_evaluasi_tekanan.json")
    rotasi = load("V_4_rotasi_360.json")
    ablasi = load("V_2_ablation.json")
    angle = load("VII_1_sudut_perspektif.json")
    foto_rows = load("VII_1_pembacaan_foto_nyata.json")
    foto_sum = load("VII_1_ringkasan_pembacaan_foto.json")

    res = {
        "dibuat": datetime.now().isoformat(timespec="seconds"),
        "definisi": {
            "keberhasilan_baca": (
                "Data sintetis: persentase soal yang prediksi OMR-nya sama dengan pola "
                "isian acak/ground truth (termasuk mengenali kosong dan ganda). "
                "Foto nyata: persentase soal yang menghasilkan bacaan tunggal valid "
                "(cocok atau berbeda dari kunci default), karena ground truth tidak tersedia."
            ),
            "kegagalan_baca": (
                "Data sintetis: 100% dikurangi keberhasilan baca; rincian menurut "
                "output OMR (terbaca berbeda, tidak terbaca, terbaca ganda, ragu). "
                "Foto nyata: output tidak terbaca + terbaca ganda + ragu."
            ),
            "kunci_default": (
                "Kunci A-E berulang; 'cocok kunci default' bukan penilaian benar/salah "
                "ujian dan bukan ukuran mutu baca OMR."
            ),
        },
        "sumber": [
            "V_1_evaluasi_utama.json",
            "IV_4_hasil_holdout.json",
            "V_3_evaluasi_tekanan.json",
            "V_4_rotasi_360.json",
            "V_2_ablation.json",
            "VII_1_sudut_perspektif.json",
            "VII_1_pembacaan_foto_nyata.json",
            "VII_1_ringkasan_pembacaan_foto.json",
        ],
    }
    tidy = []

    def add_tidy(kelompok, situasi, unit, jumlah_unit, d, sumber, catatan=""):
        row = dict(
            kelompok=kelompok, situasi=situasi, unit=unit, jumlah_unit=jumlah_unit,
            target_soal=d.get("target_soal"), dasar_penilaian=d.get("dasar_penilaian", ""),
            berhasil_baca=d.get("berhasil_baca"), persen_berhasil_baca=d.get("persen_berhasil_baca"),
            gagal_baca=d.get("gagal_baca"), persen_gagal_baca=d.get("persen_gagal_baca"),
            cocok_kunci_default=d.get("cocok_kunci_default"),
            persen_cocok_kunci_default=d.get("persen_cocok_kunci_default"),
            berbeda_kunci_default=d.get("berbeda_kunci_default"),
            persen_berbeda_kunci_default=d.get("persen_berbeda_kunci_default"),
            tidak_terbaca=d.get("tidak_terbaca"),
            persen_tidak_terbaca=d.get("persen_tidak_terbaca"),
            terbaca_ganda=d.get("terbaca_ganda"),
            persen_terbaca_ganda=d.get("persen_terbaca_ganda"),
            ragu=d.get("ragu"), persen_ragu=d.get("persen_ragu"),
            gagal_berbeda=d.get("gagal_berbeda"),
            gagal_tidak_terbaca=d.get("gagal_tidak_terbaca"),
            gagal_terbaca_ganda=d.get("gagal_terbaca_ganda"),
            gagal_ragu=d.get("gagal_ragu"),
            kombinasi_semua_sesuai=d.get("kombinasi_semua_sesuai"),
            persen_kombinasi_semua_sesuai=d.get("persen_kombinasi_semua_sesuai"),
            sumber=sumber, catatan=catatan,
        )
        tidy.append(row)

    # ---------------- Evaluasi utama ----------------
    utama_all = classify_questions(utama_rows)
    utama_all.update(berhasil_baca=utama_all["sesuai_isian"],
                     persen_berhasil_baca=utama_all["persen_sesuai"],
                     persen_gagal_baca=utama_all["persen_gagal"])
    utama_cond = []
    for cond in COND_ORDER:
        rs = [r for r in utama_rows if r["condition"] == cond]
        d = classify_questions(rs)
        d.update(berhasil_baca=d["sesuai_isian"], persen_berhasil_baca=d["persen_sesuai"],
                 persen_gagal_baca=d["persen_gagal"], kondisi=cond,
                 label=COND_LABEL[cond], jumlah_lembar=len(rs),
                 waktu_rata=round(sum(r["time_s"] for r in rs) / len(rs), 2))
        utama_cond.append(d)
        add_tidy("Evaluasi utama", COND_LABEL[cond], "lembar", len(rs), d,
                 "V_1_evaluasi_utama.json")
    utama_all.update(jumlah_lembar=len(utama_rows),
                     waktu_rata=round(sum(r["time_s"] for r in utama_rows) / len(utama_rows), 2))
    add_tidy("Evaluasi utama", "Total", "lembar", len(utama_rows), utama_all,
             "V_1_evaluasi_utama.json")
    res["utama"] = dict(total=utama_all, per_kondisi=utama_cond)

    # ---------------- Hold-out ----------------
    hold_all = classify_questions(holdout_rows)
    hold_all.update(berhasil_baca=hold_all["sesuai_isian"],
                    persen_berhasil_baca=hold_all["persen_sesuai"],
                    persen_gagal_baca=hold_all["persen_gagal"])
    hold_cond = []
    for cond in COND_ORDER:
        rs = [r for r in holdout_rows if norm_cond(r["condition"]) == cond]
        d = classify_questions(rs)
        d.update(berhasil_baca=d["sesuai_isian"], persen_berhasil_baca=d["persen_sesuai"],
                 persen_gagal_baca=d["persen_gagal"], kondisi=cond,
                 label=COND_LABEL[cond], jumlah_lembar=len(rs),
                 waktu_rata=round(sum(r["time_s"] for r in rs) / len(rs), 2),
                 status_agregat_ok=sum(1 for r in rs if r.get("counts_ok")))
        hold_cond.append(d)
        add_tidy("Hold-out", COND_LABEL[cond], "lembar", len(rs), d,
                 "IV_4_hasil_holdout.json")
    hold_all.update(jumlah_lembar=len(holdout_rows),
                    waktu_rata=round(sum(r["time_s"] for r in holdout_rows) / len(holdout_rows), 2),
                    status_agregat_ok=sum(1 for r in holdout_rows if r.get("counts_ok")))
    add_tidy("Hold-out", "Total", "lembar", len(holdout_rows), hold_all,
             "IV_4_hasil_holdout.json")
    hold_failures = []
    for r in holdout_rows:
        for q in r.get("per_question", []):
            if not q.get("ok"):
                hold_failures.append(dict(
                    file=r["file"], peserta=r.get("peserta"), kondisi=norm_cond(r["condition"]),
                    q=q.get("q"), truth=q.get("truth"), pred=q.get("pred"),
                    status=q.get("status"),
                ))
    res["holdout"] = dict(total=hold_all, per_kondisi=hold_cond, kegagalan=hold_failures)

    # ---------------- Tekanan & variasi N ----------------
    stress_all = classify_questions(stress_rows)
    stress_all.update(berhasil_baca=stress_all["sesuai_isian"],
                      persen_berhasil_baca=stress_all["persen_sesuai"],
                      persen_gagal_baca=stress_all["persen_gagal"])
    stress_all.update(jumlah_lembar=len(stress_rows))
    add_tidy("Tekanan & variasi N", "Total", "lembar", len(stress_rows), stress_all,
             "V_3_evaluasi_tekanan.json")
    grouped = defaultdict(list)
    for r in stress_rows:
        grouped[(r["issue"], str(r["level"]))].append(r)
    stress_items = []
    for (issue, level), rs in grouped.items():
        d = classify_questions(rs)
        d.update(berhasil_baca=d["sesuai_isian"], persen_berhasil_baca=d["persen_sesuai"],
                 persen_gagal_baca=d["persen_gagal"], issue=issue, level=level,
                 issue_label=ISSUE_LABEL.get(issue, issue),
                 level_label=LEVEL_LABEL.get(level, level),
                 jumlah_lembar=len(rs))
        stress_items.append(d)
        add_tidy("Tekanan & variasi N", f"{d['issue_label']} — {d['level_label']}",
                 "lembar", len(rs), d, "V_3_evaluasi_tekanan.json")
    res["tekanan"] = dict(total=stress_all, per_situasi=stress_items)

    # ---------------- Rotasi 360 ----------------
    rot_items = []
    rot_total_target = 0
    rot_total_sesuai = 0
    rot_counts = Counter()
    for label, key in (("Foto datar (plain)", "plain"), ("Miring + bayangan (tilt_shadow)", "tilt_shadow")):
        rs = rotasi["rows"]
        if key == "plain":
            rs = [r for r in rs if not r.get("tilt") and not r.get("shadow")]
        else:
            rs = [r for r in rs if r.get("tilt") or r.get("shadow")]
        total = 20 * len(rs)
        sesuai = sum(round((r.get("percentage") or 0) / 100.0 * 20) for r in rs)
        c = Counter()
        for r in rs:
            for k in ("correct", "blank", "multiple", "uncertain"):
                c[k] += int(r.get(k, 0))
        beda = max(0, total - (c["correct"] + c["blank"] + c["multiple"] + c["uncertain"]))
        d = dict(
            target_soal=total, sesuai_isian=sesuai, persen_sesuai=pct(sesuai, total),
            gagal_baca=total - sesuai, persen_gagal=pct(total - sesuai, total),
            berhasil_baca=sesuai, persen_berhasil_baca=pct(sesuai, total),
            persen_gagal_baca=pct(total - sesuai, total),
            gagal_berbeda=total - sesuai, gagal_tidak_terbaca=0, gagal_terbaca_ganda=0,
            gagal_ragu=0, gagal_lain=0,
            cocok_kunci_default=c["correct"], persen_cocok_kunci_default=pct(c["correct"], total),
            berbeda_kunci_default=beda, persen_berbeda_kunci_default=pct(beda, total),
            tidak_terbaca=c["blank"], persen_tidak_terbaca=pct(c["blank"], total),
            terbaca_ganda=c["multiple"], persen_terbaca_ganda=pct(c["multiple"], total),
            ragu=c["uncertain"], persen_ragu=pct(c["uncertain"], total),
            jumlah_sudut=len(rs),
            jumlah_lembar=len(rs),
            waktu_rata=round(sum(r["time_s"] for r in rs) / len(rs), 2) if rs else None,
            dasar_penilaian="pola isian acak (lembar contoh 20 isian benar)",
        )
        rot_items.append(d)
        rot_total_target += total
        rot_total_sesuai += sesuai
        rot_counts.update(c)
        add_tidy("Uji rotasi 360°", label, "sudut", len(rs), d, "V_4_rotasi_360.json")
    rot_all = dict(
        target_soal=rot_total_target, sesuai_isian=rot_total_sesuai,
        persen_sesuai=pct(rot_total_sesuai, rot_total_target),
        gagal_baca=rot_total_target - rot_total_sesuai,
        persen_gagal=pct(rot_total_target - rot_total_sesuai, rot_total_target),
        berhasil_baca=rot_total_sesuai, persen_berhasil_baca=pct(rot_total_sesuai, rot_total_target),
        persen_gagal_baca=pct(rot_total_target - rot_total_sesuai, rot_total_target),
        gagal_berbeda=rot_total_target - rot_total_sesuai,
        gagal_tidak_terbaca=0, gagal_terbaca_ganda=0, gagal_ragu=0, gagal_lain=0,
        cocok_kunci_default=rot_counts["correct"],
        persen_cocok_kunci_default=pct(rot_counts["correct"], rot_total_target),
        berbeda_kunci_default=0, persen_berbeda_kunci_default=0.0,
        tidak_terbaca=rot_counts["blank"], persen_tidak_terbaca=pct(rot_counts["blank"], rot_total_target),
        terbaca_ganda=rot_counts["multiple"],
        persen_terbaca_ganda=pct(rot_counts["multiple"], rot_total_target),
        ragu=rot_counts["uncertain"], persen_ragu=pct(rot_counts["uncertain"], rot_total_target),
        jumlah_sudut=sum(it["jumlah_sudut"] for it in rot_items),
        jumlah_lembar=sum(it["jumlah_lembar"] for it in rot_items),
        dasar_penilaian="pola isian acak (lembar contoh 20 isian benar)",
    )
    add_tidy("Uji rotasi 360°", "Total", "sudut", rot_all["jumlah_sudut"], rot_all,
             "V_4_rotasi_360.json")
    res["rotasi"] = dict(total=rot_all, per_kondisi=rot_items)

    # ---------------- Uji sudut perspektif ----------------
    angle_items = []
    ang_total_komb = ang_ok_komb = ang_total_soal = ang_soal_sesuai = 0
    for blk in angle:
        cells = [c for row in blk["grid"] for c in row]
        komb = len(cells)
        ok_komb = sum(1 for c in cells if c.get("state") == "OK" or float(c.get("pct", 0)) == 100.0)
        soal_total = 20 * komb
        soal_sesuai = sum(int(c.get("correct") if c.get("correct") is not None else round(float(c.get("pct", 0)) / 100 * 20)) for c in cells)
        d = dict(
            fill=str(blk["fill"]), kombinasi=komb,
            kombinasi_semua_sesuai=ok_komb,
            persen_kombinasi_semua_sesuai=pct(ok_komb, komb),
            kombinasi_tidak_seluruhnya=komb - ok_komb,
            target_soal=soal_total, sesuai_isian=soal_sesuai,
            persen_sesuai=pct(soal_sesuai, soal_total),
            gagal_baca=soal_total - soal_sesuai,
            persen_gagal=pct(soal_total - soal_sesuai, soal_total),
            berhasil_baca=soal_sesuai, persen_berhasil_baca=pct(soal_sesuai, soal_total),
            persen_gagal_baca=pct(soal_total - soal_sesuai, soal_total),
            gagal_berbeda=None, gagal_tidak_terbaca=None, gagal_terbaca_ganda=None,
            gagal_ragu=None,
            cocok_kunci_default=soal_sesuai,
            persen_cocok_kunci_default=pct(soal_sesuai, soal_total),
            berbeda_kunci_default=None, persen_berbeda_kunci_default=None,
            tidak_terbaca=None, persen_tidak_terbaca=None,
            terbaca_ganda=None, persen_terbaca_ganda=None,
            ragu=None, persen_ragu=None,
            dasar_penilaian="pola isian acak (lembar contoh 20 isian benar vs kunci default)",
            catatan=("Artefak lama hanya merekam state/pct/correct per kombinasi; "
                     "rincian terbaca berbeda/tidak terbaca/ganda/ragu tidak tersedia."),
        )
        angle_items.append(d)
        ang_total_komb += komb
        ang_ok_komb += ok_komb
        ang_total_soal += soal_total
        ang_soal_sesuai += soal_sesuai
        add_tidy("Uji sudut perspektif", f"fill {blk['fill']}", "kombinasi", komb, d,
                 "VII_1_sudut_perspektif.json",
                 "rincian jenis kegagalan tidak terekam pada artefak sudut")
    ang_all = dict(
        kombinasi=ang_total_komb, kombinasi_semua_sesuai=ang_ok_komb,
        persen_kombinasi_semua_sesuai=pct(ang_ok_komb, ang_total_komb),
        kombinasi_tidak_seluruhnya=ang_total_komb - ang_ok_komb,
        target_soal=ang_total_soal, sesuai_isian=ang_soal_sesuai,
        persen_sesuai=pct(ang_soal_sesuai, ang_total_soal),
        gagal_baca=ang_total_soal - ang_soal_sesuai,
        persen_gagal=pct(ang_total_soal - ang_soal_sesuai, ang_total_soal),
        berhasil_baca=ang_soal_sesuai,
        persen_berhasil_baca=pct(ang_soal_sesuai, ang_total_soal),
        persen_gagal_baca=pct(ang_total_soal - ang_soal_sesuai, ang_total_soal),
        gagal_berbeda=None, gagal_tidak_terbaca=None, gagal_terbaca_ganda=None,
        gagal_ragu=None,
        cocok_kunci_default=ang_soal_sesuai,
        persen_cocok_kunci_default=pct(ang_soal_sesuai, ang_total_soal),
        berbeda_kunci_default=None, persen_berbeda_kunci_default=None,
        tidak_terbaca=None, persen_tidak_terbaca=None,
        terbaca_ganda=None, persen_terbaca_ganda=None,
        ragu=None, persen_ragu=None,
        dasar_penilaian="pola isian acak (lembar contoh 20 isian benar vs kunci default)",
        catatan=("Total soal sesuai dihitung dari field correct tiap kombinasi. "
                 "Rincian terbaca berbeda/tidak terbaca/ganda/ragu tidak terekam."),
    )
    add_tidy("Uji sudut perspektif", "Total", "kombinasi", ang_total_komb, ang_all,
             "VII_1_sudut_perspektif.json",
             "rincian jenis kegagalan tidak terekam pada artefak sudut")
    res["sudut"] = dict(total=ang_all, per_fill=angle_items)

    # ---------------- Ablation / eksperimen pembanding ----------------
    abl_items = []
    for v in ablasi:
        rows = v["rows"]
        total = 20 * len(rows)
        sesuai = sum(round(r.get("q_accuracy", 0) / 100.0 * 20) for r in rows)
        c = Counter()
        for r in rows:
            for k in ("correct", "incorrect", "blank", "multiple", "uncertain"):
                c[k] += int(r.get(k, 0))
        beda = max(0, total - (c["correct"] + c["incorrect"] + c["blank"] + c["multiple"] + c["uncertain"]))
        d = dict(
            name=v["name"], target_soal=total, sesuai_isian=sesuai,
            persen_sesuai=pct(sesuai, total), gagal_baca=total - sesuai,
            persen_gagal=pct(total - sesuai, total),
            berhasil_baca=sesuai, persen_berhasil_baca=pct(sesuai, total),
            persen_gagal_baca=pct(total - sesuai, total),
            gagal_berbeda=None, gagal_tidak_terbaca=None, gagal_terbaca_ganda=None,
            gagal_ragu=None,
            cocok_kunci_default=c["correct"],
            persen_cocok_kunci_default=pct(c["correct"], total),
            berbeda_kunci_default=c["incorrect"],
            persen_berbeda_kunci_default=pct(c["incorrect"], total),
            tidak_terbaca=c["blank"], persen_tidak_terbaca=pct(c["blank"], total),
            terbaca_ganda=c["multiple"], persen_terbaca_ganda=pct(c["multiple"], total),
            ragu=c["uncertain"], persen_ragu=pct(c["uncertain"], total),
            waktu_rata=round(sum(r["time_s"] for r in rows) / len(rows), 2),
            jumlah_lembar=len(rows),
            dasar_penilaian="pola isian acak (ground truth per soal)",
            catatan=("Rincian jenis kegagalan per soal tidak tersimpan pada artefak "
                     "ablation; komposisi status relatif kunci default tersedia."),
        )
        per_cond = []
        for cond in COND_ORDER:
            rs = [r for r in rows if norm_cond(r["condition"]) == cond]
            if not rs:
                continue
            ct = 20 * len(rs)
            cs = sum(round(r.get("q_accuracy", 0) / 100.0 * 20) for r in rs)
            per_cond.append(dict(kondisi=cond, label=COND_LABEL[cond],
                                 target_soal=ct, sesuai_isian=cs,
                                 persen_sesuai=pct(cs, ct),
                                 gagal_baca=ct - cs, persen_gagal=pct(ct - cs, ct)))
        d["per_kondisi"] = per_cond
        abl_items.append(d)
        add_tidy("Eksperimen pembanding", v["name"], "lembar", len(rows), d,
                 "V_2_ablation.json",
                 "rincian jenis kegagalan per soal tidak tersimpan")
    res["pembanding"] = abl_items

    # ---------------- Foto nyata ----------------
    foto_total = dict(
        jumlah_foto=foto_sum["total"]["jumlah_foto"],
        berhasil_proses=foto_sum["total"]["berhasil"],
        target_soal=foto_sum["total"]["total_soal"],
        terbaca_valid=foto_sum["total"]["terbaca_valid"],
        gagal_baca=foto_sum["total"]["total_soal"] - foto_sum["total"]["terbaca_valid"],
        persen_terbaca=foto_sum["total"]["persen_terbaca"],
        persen_gagal=foto_sum["total"]["persen_gagal"],
        cocok_kunci_default=foto_sum["total"]["sesuai_kunci"],
        persen_cocok_kunci_default=pct(foto_sum["total"]["sesuai_kunci"], foto_sum["total"]["total_soal"]),
        berbeda_kunci_default=foto_sum["total"]["beda_kunci"],
        persen_berbeda_kunci_default=pct(foto_sum["total"]["beda_kunci"], foto_sum["total"]["total_soal"]),
        tidak_terbaca=foto_sum["total"]["tidak_terbaca"],
        persen_tidak_terbaca=pct(foto_sum["total"]["tidak_terbaca"], foto_sum["total"]["total_soal"]),
        terbaca_ganda=foto_sum["total"]["terbaca_ganda"],
        persen_terbaca_ganda=pct(foto_sum["total"]["terbaca_ganda"], foto_sum["total"]["total_soal"]),
        ragu=foto_sum["total"]["ragu"],
        persen_ragu=pct(foto_sum["total"]["ragu"], foto_sum["total"]["total_soal"]),
        berhasil_baca=foto_sum["total"]["terbaca_valid"],
        persen_berhasil_baca=foto_sum["total"]["persen_terbaca"],
        persen_gagal_baca=foto_sum["total"]["persen_gagal"],
        waktu_rata=foto_sum["total"].get("rata_waktu_s"),
        dasar_penilaian="bacaan tunggal valid (tanpa ground truth)",
        catatan="Kunci default A-E berulang; cocok kunci default bukan nilai ujian.",
    )
    times = [r["time_s"] for r in foto_rows if r.get("success")]
    if times:
        foto_total.update(waktu_min=round(min(times), 2), waktu_maks=round(max(times), 2),
                          waktu_median=round(sorted(times)[len(times) // 2], 2) if len(times) % 2 else round((sorted(times)[len(times)//2-1]+sorted(times)[len(times)//2])/2, 2))
    add_tidy("Evaluasi foto nyata", "Total", "foto", len(foto_rows), foto_total,
             "VII_1_pembacaan_foto_nyata.json",
             "tanpa ground truth; berhasil baca = bacaan tunggal valid")
    foto_situasi = []
    for g in foto_sum["per_situasi"]:
        d = dict(
            situasi=g["situasi"], kode=g["kode"], jumlah_foto=g["jumlah_foto"],
            target_soal=g["total_soal"],
            terbaca_valid=g["terbaca_valid"], gagal_baca=g["gagal_baca"],
            persen_terbaca=g["persen_terbaca"], persen_gagal=g["persen_gagal"],
            berhasil_baca=g["terbaca_valid"],
            persen_berhasil_baca=g["persen_terbaca"],
            persen_gagal_baca=g["persen_gagal"],
            cocok_kunci_default=g["sesuai_kunci"],
            persen_cocok_kunci_default=g["persen_sesuai_kunci"],
            berbeda_kunci_default=g["beda_kunci"],
            persen_berbeda_kunci_default=g["persen_beda_kunci"],
            tidak_terbaca=g["tidak_terbaca"],
            persen_tidak_terbaca=pct(g["tidak_terbaca"], g["total_soal"]),
            terbaca_ganda=g["terbaca_ganda"],
            persen_terbaca_ganda=pct(g["terbaca_ganda"], g["total_soal"]),
            ragu=g["ragu"], persen_ragu=pct(g["ragu"], g["total_soal"]),
            gagal_berbeda=None, gagal_tidak_terbaca=None, gagal_terbaca_ganda=None,
            gagal_ragu=None,
            dasar_penilaian="bacaan tunggal valid (tanpa ground truth)",
        )
        foto_situasi.append(d)
        add_tidy("Evaluasi foto nyata", g["situasi"], "foto", g["jumlah_foto"], d,
                 "VII_1_ringkasan_pembacaan_foto.json",
                 "tanpa ground truth; berhasil baca = bacaan tunggal valid")
    screenshot_file = "VII_1_persen_terbaca_per_foto.png"
    res["foto_nyata"] = dict(total=foto_total, per_situasi=foto_situasi,
                             per_foto=foto_rows, grafik=screenshot_file)

    # ---------------- Ringkasan lintas situasi ----------------
    def overview(kelompok, unit, jumlah_unit, d, dasar, catatan=""):
        return dict(kelompok=kelompok, unit=unit, jumlah_unit=jumlah_unit,
                    target_soal=d["target_soal"], berhasil_baca=d["berhasil_baca"],
                    persen_berhasil_baca=d["persen_berhasil_baca"],
                    gagal_baca=d["gagal_baca"], persen_gagal_baca=d["persen_gagal_baca"],
                    cocok_kunci_default=d.get("cocok_kunci_default"),
                    persen_cocok_kunci_default=d.get("persen_cocok_kunci_default"),
                    dasar_penilaian=dasar, catatan=catatan)

    ringkasan = [
        overview("Evaluasi utama", "lembar", 20, utama_all,
                 "pola isian acak (ground truth per soal)"),
        overview("Hold-out", "lembar", 20, hold_all,
                 "pola isian acak (ground truth per soal)"),
        overview("Uji tekanan & variasi N", "lembar", 38, stress_all,
                 "pola isian acak (ground truth per soal)"),
        overview("Uji rotasi 360°", "sudut", rot_all["jumlah_sudut"], rot_all,
                 "pola isian acak (lembar contoh 20 isian benar)"),
        overview("Uji sudut perspektif", "kombinasi", ang_total_komb, ang_all,
                 "pola isian acak (estimasi dari cocok kunci)",
                 "rincian jenis kegagalan tidak terekam pada artefak sudut"),
        overview("Evaluasi foto nyata", "foto", len(foto_rows), foto_total,
                 "bacaan tunggal valid (tanpa ground truth)",
                 "kunci default A-E; cocok kunci bukan nilai ujian"),
    ]
    res["ringkasan"] = ringkasan

    (A / "VII_ringkasan_pembacaan.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")

    fieldnames = [
        "kelompok", "situasi", "unit", "jumlah_unit", "target_soal",
        "dasar_penilaian", "berhasil_baca", "persen_berhasil_baca",
        "gagal_baca", "persen_gagal_baca",
        "cocok_kunci_default", "persen_cocok_kunci_default",
        "berbeda_kunci_default", "persen_berbeda_kunci_default",
        "tidak_terbaca", "persen_tidak_terbaca",
        "terbaca_ganda", "persen_terbaca_ganda",
        "ragu", "persen_ragu",
        "gagal_berbeda", "gagal_tidak_terbaca", "gagal_terbaca_ganda", "gagal_ragu",
        "kombinasi_semua_sesuai", "persen_kombinasi_semua_sesuai",
        "sumber", "catatan",
    ]
    with (A / "VII_ringkasan_pembacaan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in tidy:
            w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in fieldnames})

    def fmt_num(x):
        return "-" if x is None else str(x)

    def fmt_pct(x):
        return "-" if x is None else f"{x:.2f}".replace(".", ",")

    lines = [
        "# Ringkasan Keberhasilan/Kegagalan Membaca Isian Acak (VII)",
        "",
        "Sumber: artefak run nyata di `report_assets/crispdm/`; tidak ada run ulang "
        "data sintetis. Foto nyata memakai run `VII_1_*`.",
        "",
        "## Ringkasan lintas situasi",
        "",
        "| Situasi | Unit | n | Target soal | Berhasil baca | % | Gagal baca | % | Dasar |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in ringkasan:
        lines.append(
            f"| {r['kelompok']} | {r['unit']} | {r['jumlah_unit']} | {r['target_soal']} | "
            f"{r['berhasil_baca']} | {fmt_pct(r['persen_berhasil_baca'])} | "
            f"{r['gagal_baca']} | {fmt_pct(r['persen_gagal_baca'])} | {r['dasar_penilaian']} |"
        )
    lines += ["", "## Rincian per situasi", ""]
    for r in tidy:
        lines.append(
            f"- **{r['kelompok']} / {r['situasi']}** ({r['jumlah_unit']} {r['unit']}): "
            f"target {r['target_soal']} soal; berhasil baca {fmt_num(r['berhasil_baca'])} "
            f"({fmt_pct(r['persen_berhasil_baca'])}%), gagal baca {fmt_num(r['gagal_baca'])} "
            f"({fmt_pct(r['persen_gagal_baca'])}%). "
            f"Komposisi status: cocok kunci {fmt_num(r['cocok_kunci_default'])}, "
            f"berbeda kunci {fmt_num(r['berbeda_kunci_default'])}, "
            f"tidak terbaca {fmt_num(r['tidak_terbaca'])}, "
            f"terbaca ganda {fmt_num(r['terbaca_ganda'])}, ragu {fmt_num(r['ragu'])}."
        )
    (A / "VII_ringkasan_pembacaan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("SELESAI:", A / "VII_ringkasan_pembacaan.json")
    for r in ringkasan:
        print(f"{r['kelompok']:<28} {r['berhasil_baca']}/{r['target_soal']} "
              f"({fmt_pct(r['persen_berhasil_baca'])}%) gagal {r['gagal_baca']} "
              f"({fmt_pct(r['persen_gagal_baca'])}%)")
    print("--- tekanan ---")
    for it in stress_items:
        print(f"{it['issue_label']:<28} {it['level_label']:<32} {it['sesuai_isian']}/{it['target_soal']} "
              f"({it['persen_sesuai']}%) gagal {it['gagal_baca']} "
              f"[beda {it['gagal_berbeda']}, K {it['gagal_tidak_terbaca']}, "
              f"G {it['gagal_terbaca_ganda']}, R {it['gagal_ragu']}]")


if __name__ == "__main__":
    main()
