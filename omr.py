"""قراءة التظليل من أوراق الاختبار وتصحيحها تلقائيًا من مفتاح الإجابة."""
import re
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image, ImageOps

CHOICES = ["A", "B", "C", "D"]


def load_image(path_or_file):
    im = Image.open(path_or_file)
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if max(w, h) > 2200:
        k = 2200 / max(w, h)
        im = im.resize((int(w * k), int(h * k)), Image.LANCZOS)
    return np.array(im)[:, :, ::-1].copy()


def _circles(gray):
    h, w = gray.shape
    binv = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 8
    )
    cnts, _ = cv2.findContours(binv, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    lo, hi = w * 0.008, w * 0.075
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        if not (lo <= cw <= hi and lo <= ch <= hi):
            continue
        if not 0.65 <= cw / max(ch, 1) <= 1.45:
            continue
        area = cv2.contourArea(c)
        per = cv2.arcLength(c, True)
        if per == 0 or area < 0.32 * cw * ch:
            continue
        circ = 4 * np.pi * area / (per * per)
        if circ < 0.55:
            continue
        out.append((x + cw / 2, y + ch / 2, (cw + ch) / 4))
    out.sort(key=lambda t: -t[2])
    kept = []
    for cx, cy, r in out:
        if all((cx - kx) ** 2 + (cy - ky) ** 2 > (0.55 * kr) ** 2 for kx, ky, kr in kept):
            kept.append((cx, cy, r))
    return kept


def _cluster(vals, tol):
    vals = sorted(vals)
    groups = []
    for v in vals:
        if groups and v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


def _deskew(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    w = gray.shape[1]
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, 90, minLineLength=max(w // 5, 80), maxLineGap=12)
    if lines is None:
        return img
    angs = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 18:
            angs.append(a)
    if not angs:
        return img
    a = float(np.median(angs))
    if abs(a) < 0.15:
        return img
    h = gray.shape[0]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))


def find_grid(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cs = _circles(gray)
    if len(cs) < 6:
        return None
    r_med = float(np.median([c[2] for c in cs]))
    cs = [c for c in cs if 0.55 * r_med <= c[2] <= 1.75 * r_med]
    best = None
    radii = sorted(set(round(c[2]) for c in cs))
    tried = set()
    for rr in radii:
        sel = [c for c in cs if abs(c[2] - rr) <= max(2.5, 0.30 * rr)]
        key = tuple(sorted(id(c) for c in sel))
        if len(sel) < 6 or key in tried:
            continue
        tried.add(key)
        r = float(np.median([c[2] for c in sel]))
        cols = _cluster([c[0] for c in sel], 0.85 * r)
        cols = [g for g in cols if len(g) >= 2]
        if len(cols) < 4:
            continue
        xs = [float(np.median(g)) for g in cols]
        for i in range(len(xs) - 3):
            run = [i]
            for j in range(i + 1, len(xs)):
                gap = xs[j] - xs[run[-1]]
                if len(run) == 1:
                    if 1.5 * r <= gap <= 5.5 * r:
                        run.append(j)
                    else:
                        break
                else:
                    ref = xs[run[1]] - xs[run[0]]
                    if abs(gap - ref) <= 0.40 * ref:
                        run.append(j)
                    else:
                        break
            if len(run) < 4:
                continue
            run = run[:5]
            cand_x = [xs[k] for k in run]
            pts = [c for c in sel if min(abs(c[0] - x) for x in cand_x) <= 0.85 * r]
            rows = _cluster([c[1] for c in pts], 0.9 * r)
            rows = [g for g in rows if len(g) >= 2]
            score = len(rows) * len(run)
            if len(rows) >= 2 and (best is None or score > best[0]):
                best = (score, cand_x, [float(np.median(g)) for g in rows], r)
    if best is None:
        return None
    _, cand_x, row_ys, r = best
    if len(row_ys) >= 3:
        diffs = np.diff(row_ys)
        valid_diffs = diffs[diffs < 1.8 * max(np.min(diffs), 1.0)]
        pitch = float(np.median(valid_diffs)) if len(valid_diffs) else 0.0
        filled = [row_ys[0]]
        for y in row_ys[1:]:
            k = int(round((y - filled[-1]) / pitch)) if pitch > 0 else 1
            for t in range(1, max(k, 1)):
                filled.append(filled[-1] + (y - filled[-1]) / (k - t + 1))
            filled.append(y)
        row_ys = filled
    bubble_x = cand_x[:4]
    order = sorted(bubble_x)
    abcd = [order[3], order[2], order[1], order[0]]
    rows = [[(x, y) for x in abcd] for y in row_ys]
    return {"rows": rows, "r": r, "pitch": (order[3] - order[0]) / 3}


def _fallback_shaded_answers(img, max_questions: int = 20) -> List[Dict[str, str]]:
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    roi = gray[int(h * 0.22) : h, 0:w]
    if roi.size == 0:
        return []

    _, dark_mask = cv2.threshold(roi, 115, 255, cv2.THRESH_BINARY_INV)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    shaded = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, kernel)
    cnts, _ = cv2.findContours(shaded, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    blobs = []
    roi_h, roi_w = roi.shape
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        area = cv2.contourArea(c)
        if area < (roi_w * roi_h * 0.0002) or area > (roi_w * roi_h * 0.02):
            continue
        if cw < 12 or ch < 12 or cw > roi_w * 0.25 or ch > roi_h * 0.15:
            continue
        blobs.append((y, x, cw, ch))

    blobs.sort(key=lambda b: (b[0] // 35, b[1]))
    results: List[Dict[str, str]] = []
    try:
        import pytesseract

        for y, x, cw, ch in blobs[:max_questions]:
            pad = 10
            crop = roi[max(0, y - pad) : min(roi_h, y + ch + pad), max(0, x - pad) : min(roi_w, x + cw + pad)]
            if crop.size == 0:
                continue
            up = cv2.resize(crop, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
            txt = pytesseract.image_to_string(up, lang="eng", config="--psm 10 -c tessedit_char_whitelist=ABCD").strip().upper()
            m = re.search(r"[ABCD]", txt)
            if m:
                results.append({"choice": m.group(0), "state": "ok"})
    except Exception:
        pass
    return results


def read_sheet(img):
    img = _deskew(img)
    h_img, w_img = img.shape[:2]
    default_strip = img[0 : int(h_img * 0.25), :, ::-1]

    grid = find_grid(img)
    if grid is None:
        fb_answers = _fallback_shaded_answers(img)
        return {
            "ok": bool(fb_answers),
            "error": "تمت القراءة الاحتياطية للتظليل" if fb_answers else "لم يُعثر على شبكة تظليل قياسية.",
            "answers": fb_answers,
            "name_strip": default_strip,
        }

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    r = grid["r"]
    ys = [row[0][1] for row in grid["rows"]]
    x0 = int(max(0, min(p[0] for row in grid["rows"] for p in row) - 2 * r))
    x1 = int(min(gray.shape[1], max(p[0] for row in grid["rows"] for p in row) + 2 * r))
    y0 = int(max(0, min(ys) - 2 * r))
    y1 = int(min(gray.shape[0], max(ys) + 2 * r))
    region = gray[y0:y1, x0:x1]
    thr, _ = cv2.threshold(region, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = min(thr, 175)

    bb, gg, rr_ = [img[:, :, i].astype(np.int16) for i in range(3)]
    red = (rr_ - gg > 55) & (rr_ - bb > 45)
    dark = ((gray < thr) & ~red).astype(np.uint8)
    yy, xx = np.ogrid[: gray.shape[0], : gray.shape[1]]

    answers, ratios = [], []
    for row in grid["rows"]:
        vals = []
        for (cx, cy) in row:
            rad = 0.58 * r
            ya, yb = int(cy - rad), int(cy + rad) + 1
            xa, xb = int(cx - rad), int(cx + rad) + 1
            sub = dark[max(ya, 0) : yb, max(xa, 0) : xb]
            m = ((yy[max(ya, 0) : yb] - cy) ** 2 + (xx[:, max(xa, 0) : xb] - cx) ** 2) <= rad * rad
            vals.append(float(sub[m].mean()) if m.any() else 0.0)
        ratios.append(vals)
        srt = sorted(range(4), key=lambda k: -vals[k])
        top, sec = vals[srt[0]], vals[srt[1]]
        if top < 0.25:
            answers.append({"choice": "", "state": "blank"})
        elif sec >= 0.38:
            picks = [CHOICES[k] for k in range(4) if vals[k] >= 0.38]
            answers.append({"choice": "".join(picks), "state": "multi"})
        elif top < 0.40 or top - sec < 0.15:
            answers.append({"choice": CHOICES[srt[0]], "state": "unsure"})
        else:
            answers.append({"choice": CHOICES[srt[0]], "state": "ok"})

    pitch_y = (ys[-1] - ys[0]) / max(len(ys) - 1, 1) if len(ys) > 1 else 3 * r
    ny0 = int(max(0, ys[0] - 4.2 * pitch_y))
    ny1 = int(max(ny0 + 10, ys[0] - 1.6 * pitch_y))
    name_strip = img[ny0:ny1, :, ::-1]
    return {"ok": True, "answers": answers, "ratios": ratios, "name_strip": name_strip, "rows": len(ys)}


def grade_answers(student_answers: Dict[str, str], key_items: List[Dict[str, object]]) -> Dict[str, float]:
    earned: Dict[str, float] = {}
    for k in key_items:
        q_id = str(k["q"])
        marks = float(k.get("marks", 1) or 1)
        expected = str(k.get("answer") or "").strip().upper()
        given = str(student_answers.get(q_id) or "").strip().upper()
        earned[q_id] = marks if (expected and given and expected in given) else 0.0
    return earned
