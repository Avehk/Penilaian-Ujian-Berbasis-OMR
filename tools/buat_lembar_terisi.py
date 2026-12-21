"""Create synthetic filled answer sheets (clean + photo-like distortions) with ground truth."""
import sys, json
from pathlib import Path
import numpy as np
import cv2

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
from modules.buat_template import TemplateBuilder
from modules.cetak_pdf import PDFGenerator

ASSETS = PROJECT / "report_assets"
SHEETS = ASSETS / "sheets"
SHEETS.mkdir(parents=True, exist_ok=True)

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

def pencil_fill(img, cx, cy, r, rng):
    """Draw a realistic textured pencil fill (strokes + paper gaps)."""
    rr = int(round(r * 0.84))
    x1, y1 = cx - rr - 2, cy - rr - 2
    x2, y2 = cx + rr + 3, cy + rr + 3
    roi = img[y1:y2, x1:x2].copy()
    if roi.size == 0:
        return img
    overlay = roi.copy()
    # dense random strokes, grayscale levels typical of 2B pencil
    for _ in range(int(rr * 3.2)):
        ang = rng.uniform(0, 2 * np.pi)
        rad = rng.uniform(0, rr * 0.86)
        px = int(rr + 2 + rad * np.cos(ang)); py = int(rr + 2 + rad * np.sin(ang))
        qx = px + int(rng.integers(-3, 4)); qy = py + int(rng.integers(-3, 4))
        gray = int(rng.integers(38, 120))
        cv2.line(overlay, (px, py), (qx, qy), (gray, gray, gray), int(rng.integers(1, 3)), cv2.LINE_AA)
    # a few lighter paper gaps so the fill is not a flat dark disc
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
    # answers: value is option label, list of labels, or None (blank)
    for q in range(1, tmpl.num_questions + 1):
        ans = answers.get(str(q))
        if ans is None:
            continue
        labels = ans if isinstance(ans, (list, tuple)) else [ans]
        for lab in labels:
            oi = tmpl.option_labels.index(lab)
            cx, cy = to_img(*layout.question_bubble_coords[q][oi])
            r = layout.ans_bubble_radius * (sx + sy) / 2
            pencil_fill(img, cx, cy, r, rng)
    return img

def photo_effect(img, seed=0, angle=0.0, blur=0.0, brightness=1.0, noise=0.0,
                 jpeg=92, lowres=False, shadow=True, margin=0.16):
    rng = np.random.default_rng(seed)
    h, w = img.shape[:2]
    # canvas background (table / scanner lid)
    bg = int(205 + rng.integers(-8, 8))
    mw, mh = int(w * margin), int(h * margin)
    canvas = np.full((h + 2*mh, w + 2*mw, 3), bg, dtype=np.uint8)
    # perspective displacement on the sheet corners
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

# --- ground-truth sheets -------------------------------------------------
participants = []

# P1: all correct
answers1 = {str(q): key[str(q)] for q in range(1, 21)}
participants.append(dict(peserta="2313510", answers=answers1, seed=11,
                         expected=dict(correct=20, incorrect=0, blank=0, multiple=0)))

# P2: wrong on 3,7,11,15, blank on 9, multiple on 13
answers2 = {str(q): key[str(q)] for q in range(1, 21)}
for q in (3, 7, 11, 15):
    correct = key[str(q)]
    idx = tmpl.option_labels.index(correct)
    answers2[str(q)] = tmpl.option_labels[(idx + 1) % 5]
answers2["9"] = None
answers2["13"] = [key["13"], tmpl.option_labels[(tmpl.option_labels.index(key["13"]) + 2) % 5]]
participants.append(dict(peserta="2307801", answers=answers2, seed=22,
                         expected=dict(correct=15, incorrect=3, blank=1, multiple=1)))

# P3: 5 wrong
answers3 = {str(q): key[str(q)] for q in range(1, 21)}
for q in (1, 6, 12, 18, 20):
    correct = key[str(q)]
    idx = tmpl.option_labels.index(correct)
    answers3[str(q)] = tmpl.option_labels[(idx + 2) % 5]
participants.append(dict(peserta="2391024", answers=answers3, seed=33,
                         expected=dict(correct=15, incorrect=5, blank=0, multiple=0)))

# P4: all correct, different participant
answers4 = {str(q): key[str(q)] for q in range(1, 21)}
participants.append(dict(peserta="2356148", answers=answers4, seed=44,
                         expected=dict(correct=20, incorrect=0, blank=0, multiple=0)))

# P5: 2 blanks, 2 wrong
answers5 = {str(q): key[str(q)] for q in range(1, 21)}
for q in (4, 14):
    answers5[str(q)] = None
for q in (8, 17):
    correct = key[str(q)]
    idx = tmpl.option_labels.index(correct)
    answers5[str(q)] = tmpl.option_labels[(idx + 1) % 5]
participants.append(dict(peserta="2324096", answers=answers5, seed=55,
                         expected=dict(correct=16, incorrect=2, blank=2, multiple=0)))

conditions = {
    "bersih": dict(),
    "miring_cahaya": dict(angle=2.2, brightness=0.92, shadow=True, jpeg=88),
    "burem_gelap": dict(blur=1.1, brightness=0.72, noise=5.0, jpeg=80),
    "foto_resolusi_rendah": dict(angle=-1.6, lowres=True, shadow=True, noise=3.0, jpeg=78),
}

manifest = []
for p in participants:
    sheet = make_sheet(p["answers"], seed=p["seed"])
    for cname, copt in conditions.items():
        img = photo_effect(sheet, seed=p["seed"] + hash(cname) % 97, **copt)
        name = f"peserta_{p['peserta']}_{cname}.jpg"
        cv2.imwrite(str(SHEETS / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        manifest.append(dict(file=name, peserta=p["peserta"], condition=cname,
                             answers={k: v for k, v in p["answers"].items()},
                             expected=p["expected"]))
        print(name, img.shape)

(ASSETS / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print("total sheets:", len(manifest))
