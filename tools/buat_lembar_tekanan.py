"""Generate stress-test sheets (20q issues + variable-N) with ground truth.

Outputs:
- report_assets/sheets_stress/*.jpg
- report_assets/manifest_stress.json
- report_assets/manifest_n.json

Uses the same clean base / photo_effect as tools/buat_lembar_terisi.py.
Variable-N base images are rendered from PDF at 200 dpi via PyMuPDF.
"""
import sys, json
from pathlib import Path
import numpy as np
import cv2

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder, ExamTemplate
from modules.cetak_pdf import PDFGenerator

ASSETS = PROJECT / "report_assets"
SHEETS = ASSETS / "sheets"
OUTDIR = ASSETS / "sheets_stress"
OUTDIR.mkdir(parents=True, exist_ok=True)

builder = TemplateBuilder()
tmpl = builder.import_from_json(ASSETS / "template_uts_pcd.json")
layout = PDFGenerator().get_layout_config(tmpl)
key = tmpl.answer_key

page_w, page_h = 595.27, 841.89
clean = cv2.imread(str(SHEETS / "lembar_bersih_200dpi.png"), cv2.IMREAD_COLOR)
H, W = clean.shape[:2]
sx, sy = W / page_w, H / page_h

def to_img(px, py):
    return int(round(px * sx)), int(round((page_h - py) * sy))

def pencil_fill(img, cx, cy, r, rng, gray_lo=38, gray_hi=120, strokes=3.2, gap=0.45):
    rr = int(round(r * 0.84))
    x1, y1 = cx - rr - 2, cy - rr - 2
    x2, y2 = cx + rr + 3, cy + rr + 3
    roi = img[y1:y2, x1:x2].copy()
    if roi.size == 0:
        return img
    overlay = roi.copy()
    for _ in range(int(rr * strokes)):
        ang = rng.uniform(0, 2 * np.pi)
        rad = rng.uniform(0, rr * 0.86)
        px = int(rr + 2 + rad * np.cos(ang)); py = int(rr + 2 + rad * np.sin(ang))
        qx = px + int(rng.integers(-3, 4)); qy = py + int(rng.integers(-3, 4))
        gray = int(rng.integers(gray_lo, gray_hi))
        cv2.line(overlay, (px, py), (qx, qy), (gray, gray, gray), int(rng.integers(1, 3)), cv2.LINE_AA)
    for _ in range(max(4, int(rr * gap))):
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

def erase_fill(img, cx, cy, r, rng, keep=0.2):
    """Blend the already-filled bubble toward white, leaving a ghost."""
    rr = int(round(r * 0.84))
    x1, y1 = cx - rr - 2, cy - rr - 2
    x2, y2 = cx + rr + 3, cy + rr + 3
    roi = img[y1:y2, x1:x2].astype(np.float32)
    if roi.size == 0:
        return img
    white = np.full_like(roi, 245.0)
    faded = roi * keep + white * (1 - keep)
    # faint smudge arcs
    for _ in range(int(rr * 0.6)):
        ang = rng.uniform(0, 2 * np.pi)
        rad = rng.uniform(0, rr * 0.8)
        px = int(rr + 2 + rad * np.cos(ang)); py = int(rr + 2 + rad * np.sin(ang))
        qx = px + int(rng.integers(-4, 5)); qy = py + int(rng.integers(-4, 5))
        gray = int(rng.integers(200, 225))
        cv2.line(faded, (px, py), (qx, qy), (gray, gray, gray), 1, cv2.LINE_AA)
    img[y1:y2, x1:x2] = faded.astype(np.uint8)
    return img

def scribble_fill(img, cx, cy, r, rng, level=2):
    """Partial scribble through a bubble (no full fill)."""
    rr = int(round(r * 0.84))
    x1, y1 = cx - rr - 2, cy - rr - 2
    x2, y2 = cx + rr + 3, cy + rr + 3
    roi = img[y1:y2, x1:x2].copy()
    if roi.size == 0:
        return img
    c = rr + 2
    gray = int(rng.integers(50, 95))
    wdt = 2 if level == 1 else 3
    cv2.line(roi, (c - rr, c - rr), (c + rr, c + rr), (gray, gray, gray), wdt, cv2.LINE_AA)
    if level >= 2:
        cv2.line(roi, (c - rr, c + rr), (c + rr, c - rr), (gray, gray, gray), wdt, cv2.LINE_AA)
    if level >= 3:
        for _ in range(5):
            px, py = int(rng.integers(c - rr, c + rr + 1)), int(rng.integers(c - rr, c + rr + 1))
            qx, qy = int(rng.integers(c - rr, c + rr + 1)), int(rng.integers(c - rr, c + rr + 1))
            cv2.line(roi, (px, py), (qx, qy), (gray, gray, gray), 2, cv2.LINE_AA)
    # clip to bubble disc
    ang = np.linspace(0, 2 * np.pi, 64)
    mask = np.zeros(roi.shape[:2], np.uint8)
    cv2.fillPoly(mask, [np.stack([c + rr * 0.86 * np.cos(ang), c + rr * 0.86 * np.sin(ang)], axis=1).astype(np.int32)], 255)
    orig = img[y1:y2, x1:x2].copy()
    orig[mask > 0] = roi[mask > 0]
    img[y1:y2, x1:x2] = orig
    return img

def photo_effect(img, seed=0, angle=0.0, blur=0.0, brightness=1.0, noise=0.0,
                 jpeg=92, lowres=False, shadow=True, margin=0.16):
    rng = np.random.default_rng(seed)
    h, w = img.shape[:2]
    bg = int(205 + rng.integers(-8, 8))
    mw, mh = int(w * margin), int(h * margin)
    canvas = np.full((h + 2*mh, w + 2*mw, 3), bg, dtype=np.uint8)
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
        Mrot = cv2.getRotationMatrix2D((cw/2, ch/2), angle, 1.0)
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
        small = cv2.resize(out, (target_w, int(out.shape[0] * target_w / out.shape[1])), interpolation=cv2.INTER_AREA)
        out = small
    ok, enc = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg])
    out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return out

COND = {
    "bersih": dict(),
    "miring_cahaya": dict(angle=2.2, brightness=0.92, shadow=True, jpeg=88),
}

def occlude_marker(img, corner):
    """Paint a neutral patch over one registration marker (clean-image coords)."""
    # marker rects (PDF pts): bl, br, tl, tr ; size 22
    rects = {"bl": (18, 18), "br": (595.27 - 40, 18), "tl": (18, 841.89 - 40), "tr": (595.27 - 40, 841.89 - 40)}
    x, y = rects[corner]
    cx, cy = to_img(x + 11, y + 11)
    p = 70
    x1, y1 = max(0, cx - p), max(0, cy - p)
    x2, y2 = min(img.shape[1], cx + p), min(img.shape[0], cy + p)
    img[y1:y2, x1:x2] = (205, 205, 205)
    return img

def make_stress_sheet(answers, specials, seed=0):
    """specials: dict q -> ('faint', level) | ('erase', keep) | ('scribble', level, secondary_label)"""
    rng = np.random.default_rng(seed)
    img = clean.copy()
    lay = layout
    for q in range(1, tmpl.num_questions + 1):
        ans = answers.get(str(q))
        spec = specials.get(q)
        if spec is None:
            if ans is None:
                continue
            labels = ans if isinstance(ans, (list, tuple)) else [ans]
            for lab in labels:
                oi = tmpl.option_labels.index(lab)
                cx, cy = to_img(*lay.question_bubble_coords[q][oi])
                r = lay.ans_bubble_radius * (sx + sy) / 2
                pencil_fill(img, cx, cy, r, rng)
        elif spec[0] == "faint":
            _, lv = spec
            oi = tmpl.option_labels.index(ans)
            cx, cy = to_img(*lay.question_bubble_coords[q][oi])
            r = lay.ans_bubble_radius * (sx + sy) / 2
            if lv == 1:
                pencil_fill(img, cx, cy, r, rng, gray_lo=150, gray_hi=185, strokes=1.8)
            elif lv == 2:
                pencil_fill(img, cx, cy, r, rng, gray_lo=175, gray_hi=205, strokes=1.2)
            else:
                pencil_fill(img, cx, cy, r, rng, gray_lo=195, gray_hi=220, strokes=0.8)
        elif spec[0] == "erase":
            _, keep = spec
            drawn = key[str(q)]
            oi = tmpl.option_labels.index(drawn)
            cx, cy = to_img(*lay.question_bubble_coords[q][oi])
            r = lay.ans_bubble_radius * (sx + sy) / 2
            pencil_fill(img, cx, cy, r, rng)
            erase_fill(img, cx, cy, r, rng, keep=keep)
        elif spec[0] == "scribble":
            _, lv, sec = spec
            oi = tmpl.option_labels.index(ans)
            cx, cy = to_img(*lay.question_bubble_coords[q][oi])
            r = lay.ans_bubble_radius * (sx + sy) / 2
            pencil_fill(img, cx, cy, r, rng)
            oi2 = tmpl.option_labels.index(sec)
            cx2, cy2 = to_img(*lay.question_bubble_coords[q][oi2])
            scribble_fill(img, cx2, cy2, r, rng, level=lv)
    return img

manifest = []

all_correct = {str(q): key[str(q)] for q in range(1, 21)}

# --- 1. Isian sangat tipis ---
for lv, tag in [(1, "L1_ringan"), (2, "L2_sedang"), (3, "L3_sangat_tipis")]:
    specials = {q: ("faint", lv) for q in range(1, 21)}
    for cname, copt in COND.items():
        sheet = make_stress_sheet(all_correct, specials, seed=100 + lv * 10)
        img = photo_effect(sheet, seed=110 + lv, **copt)
        name = f"stress_faint_{tag}_{cname}.jpg"
        cv2.imwrite(str(OUTDIR / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        manifest.append(dict(file=name, peserta="2401001", condition=cname, issue="faint", level=tag,
                             num_questions=20, answers=dict(all_correct)))
        print(name, img.shape)

# --- 2. Bekas hapusan (odd questions erased, truth = blank) ---
odd = [1, 3, 5, 7, 9, 11, 13, 15, 17, 19]
for keep, tag in [(0.15, "E1_bersih"), (0.30, "E2_sedang"), (0.50, "E3_ringan")]:
    ans = dict(all_correct)
    for q in odd:
        ans[str(q)] = None
    specials = {q: ("erase", keep) for q in odd}
    for cname, copt in COND.items():
        sheet = make_stress_sheet(ans, specials, seed=200 + int(keep * 100))
        img = photo_effect(sheet, seed=210 + int(keep * 10), **copt)
        name = f"stress_erase_{tag}_{cname}.jpg"
        cv2.imwrite(str(OUTDIR / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        manifest.append(dict(file=name, peserta="2402002", condition=cname, issue="erase", level=tag,
                             num_questions=20, answers=ans))
        print(name, img.shape)

# --- 3. Coretan ganda tak terencana (even questions) ---
even = [2, 4, 6, 8, 10, 12, 14, 16, 18, 20]
for lv, tag in [(1, "S1_ringan"), (2, "S2_sedang"), (3, "S3_tebal")]:
    specials = {}
    for q in even:
        correct = key[str(q)]
        idx = tmpl.option_labels.index(correct)
        sec = tmpl.option_labels[(idx + 2) % 5]
        specials[q] = ("scribble", lv, sec)
    for cname, copt in COND.items():
        sheet = make_stress_sheet(all_correct, specials, seed=300 + lv * 10)
        img = photo_effect(sheet, seed=310 + lv, **copt)
        name = f"stress_scribble_{tag}_{cname}.jpg"
        cv2.imwrite(str(OUTDIR / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        manifest.append(dict(file=name, peserta="2403003", condition=cname, issue="scribble", level=tag,
                             num_questions=20, answers=dict(all_correct)))
        print(name, img.shape)

# --- 4. Marker tertutup / terpotong ---
marker_cases = [
    ("occlude", "tl", "bersih"),
    ("occlude", "tl", "miring_cahaya"),
    ("crop", "right", "bersih"),
    ("crop", "right", "miring_cahaya"),
]
for kind, where, cname in marker_cases:
    copt = COND[cname]
    sheet = make_stress_sheet(all_correct, {}, seed=400)
    if kind == "occlude":
        sheet = occlude_marker(sheet, where)
    img = photo_effect(sheet, seed=410, **copt)
    if kind == "crop":
        h, w = img.shape[:2]
        img = img[:, : int(w * 0.86)]
    tag = f"M_{kind}_{where}_{cname}"
    name = f"stress_marker_{tag}.jpg"
    cv2.imwrite(str(OUTDIR / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    manifest.append(dict(file=name, peserta="2404004", condition=cname, issue="marker", level=tag,
                         num_questions=20, answers=dict(all_correct)))
    print(name, img.shape)

(ASSETS / "manifest_stress.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print("stress sheets:", len(manifest))

# --- 5. Variable number of questions ---
import fitz  # PyMuPDF
from datetime import datetime, timezone

def render_blank(n, out_png):
    labels = ["A", "B", "C", "D", "E"]
    cycle_key = {str(i): labels[(i - 1) % 5] for i in range(1, n + 1)}
    t = ExamTemplate(id=f"t{n}", title="Ujian Tengah Semester Pengolahan Citra Digital",
                     num_questions=n, num_options=5, option_labels=labels,
                     answer_key=cycle_key, instructions="x",
                     created_at=datetime.now(timezone.utc).isoformat(), schema_version="1.0")
    gen = PDFGenerator()
    pdf_bytes, lay = gen.generate_answer_sheet(t)
    pdf_path = ASSETS / f"blank_n{n}.pdf"
    pdf_path.write_bytes(pdf_bytes)
    doc = fitz.open(str(pdf_path))
    page = doc[0]
    zoom = 200 / 72
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    pix.save(str(out_png))
    doc.close()
    return t, lay, cycle_key

manifest_n = []
for n in [20, 28, 30, 32, 46, 50, 60, 72]:
    blank_png = ASSETS / f"blank_n{n}.png"
    t, lay, ckey = render_blank(n, blank_png)
    base = cv2.imread(str(blank_png), cv2.IMREAD_COLOR)
    bh, bw = base.shape[:2]
    sxn, syn = bw / page_w, bh / page_h
    # answers: all correct except q3 blank, q5 multiple, q7 wrong
    answers = {str(q): ckey[str(q)] for q in range(1, n + 1)}
    answers["3"] = None
    answers["5"] = [ckey["5"], "A" if ckey["5"] != "A" else "B"]
    if n >= 7:
        c7 = ckey["7"]
        idx7 = ["A", "B", "C", "D", "E"].index(c7)
        answers["7"] = ["A", "B", "C", "D", "E"][(idx7 + 1) % 5]
    for cname, copt in COND.items():
        rng = np.random.default_rng(500 + n)
        img = base.copy()
        for qstr, ans in answers.items():
            q = int(qstr)
            if q not in lay.question_bubble_coords:
                continue
            if ans is None:
                continue
            labels_ans = ans if isinstance(ans, list) else [ans]
            for lab in labels_ans:
                oi = ["A", "B", "C", "D", "E"].index(lab)
                px, py = lay.question_bubble_coords[q][oi]
                cx = int(round(px * sxn))
                cy = int(round((page_h - py) * syn))
                r = lay.ans_bubble_radius * (sxn + syn) / 2
                pencil_fill(img, cx, cy, r, rng)
        out = photo_effect(img, seed=600 + n, **copt)
        name = f"n{n}_{cname}.jpg"
        cv2.imwrite(str(OUTDIR / name), out, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        manifest_n.append(dict(file=name, peserta="2401001", condition=cname, issue="variable_n",
                               level=f"N{n}", num_questions=n, answers=answers,
                               answer_key=ckey))
        print(name, out.shape)

(ASSETS / "manifest_n.json").write_text(json.dumps(manifest_n, indent=2), encoding="utf-8")
print("variable-N sheets:", len(manifest_n))
