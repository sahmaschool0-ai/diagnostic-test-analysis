"""قراءة التظليل من أوراق الاختبار وتصحيحها تلقائيًا من مفتاح الإجابة."""
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image, ImageOps

from common import CHOICES


def load_image(path_or_file):
    im = Image.open(path_or_file)
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if max(w, h) > 2200:
        k = 2200 / max(w, h)
        im = im.resize((int(w * k), int(h * k)), Image.LANCZOS)
    return np.array(im)[:, :, ::-1].copy()


def _deskew(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    w = gray.shape[1]
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 720, 90, minLineLength=max(w // 5, 80), maxLineGap=12
    )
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
    return cv2.warpAffine(
        img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255)
    )


def _circles(gray):
    h, w = gray.shape
    binv = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 8
    )
    cnts, _ = cv2.findContours(binv, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    lo, hi = w * 0.008, w * 0.08
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        if not (lo <= cw <= hi and lo <= ch <= hi):
            continue
        if not 0.6 <= cw / max(ch, 1) <= 1.5:
            continue
        area = cv2.contourArea(c)
        per = cv2.arcLength(c, True)
        if per == 0 or area < 0.28 * cw * ch:
            continue
        circ = 4 * np.pi * area / (per * per)
        if circ < 0.50:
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


def find_grid(img, rtl: bool = True):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cs = _circles(gray)
    if len(cs) < 6:
        return None
    r_med = float(np.median([c[2] for c in cs]))
    cs = [c for c in cs if 0.5 * r_med <= c[2] <= 1.8 * r_med]
    best = None
    radii = sorted(set(round(c[2]) for c in cs))
    tried = set()
    for rr in radii:
        sel = [c for c in cs if abs(c[2] - rr) <= max(2.5, 0.35 * rr)]
        key = tuple(sorted(id(c) for c in sel))
        if len(sel) < 6 or key in tried:
            continue
        tried.add(key)
        r = float(np.median([c[2] for c in sel]))
        cols = _cluster([c[0] for c in sel], 0.9 * r)
        cols = [g for g in cols if len(g) >= 2]
        if len(cols) < 4:
            continue
        xs = [float(np.median(g)) for g in cols]
        for i in range(len(xs) - 3):
            run = [i]
            for j in range(i + 1, len(xs)):
                gap = xs[j] - xs[run[-1]]
                if len(run) == 1:
                    if 1.4 * r <= gap <= 6.0 * r:
                        run.append(j)
                    else:
                        break
                else:
                    ref = xs[run[1]] - xs[run[0]]
                    if abs(gap - ref) <= 0.45 * ref:
                        run.append(j)
                    else:
                        break
            if len(run) < 4:
                continue
            run = run[:5]
            cand_x = [xs[k] for k in run]
            pts = [c for c in sel if min(abs(c[0] - x) for x in cand_x) <= 0.9 * r]
            rows = _cluster([c[1] for c in pts], 0.95 * r)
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
    # rtl=True: الورقة عربية وA في أقصى اليمين؛ وإلا A في أقصى اليسار
    abcd = [order[3], order[2], order[1], order[0]] if rtl else list(order)
    rows = [[(x, y) for x in abcd] for y in row_ys]
    return {"rows": rows, "r": r, "pitch": (order[3] - order[0]) / 3}


def _scan_choice_rows_by_density(img, num_questions: int = 10, rtl: bool = True) -> List[Dict[str, str]]:
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enh = clahe.apply(gray)

    y_start = int(h * 0.22)
    y_end = int(h * 0.95)
    if y_end <= y_start:
        return []

    band = enh[y_start:y_end, int(w * 0.05) : int(w * 0.95)]
    if band.size == 0:
        return []

    _, dark = cv2.threshold(band, 130, 255, cv2.THRESH_BINARY_INV)
    row_profile = (dark > 0).mean(axis=1)
    kernel = np.ones(15, dtype=float) / 15.0
    smooth = np.convolve(row_profile, kernel, mode="same")

    row_h = max(band.shape[0] // max(num_questions, 1), 1)
    answers: List[Dict[str, str]] = []

    for q_idx in range(num_questions):
        ya = q_idx * row_h
        yb = min((q_idx + 1) * row_h, band.shape[0])
        if yb - ya < 8:
            answers.append({"choice": "", "state": "blank"})
            continue

        if smooth[ya:yb].max() < 0.015:
            answers.append({"choice": "", "state": "blank"})
            continue

        seg_w = band.shape[1] // 4
        densities = []
        for c_i in range(4):
            xa = c_i * seg_w
            xb = (c_i + 1) * seg_w if c_i < 3 else band.shape[1]
            cell = dark[ya:yb, xa:xb]
            densities.append(float((cell > 0).mean()) if cell.size else 0.0)

        if rtl:
            densities = densities[::-1]  # أول عمود من اليمين هو A
        best_i = int(np.argmax(densities))
        top_v = densities[best_i]
        sorted_v = sorted(densities, reverse=True)
        sec_v = sorted_v[1] if len(sorted_v) > 1 else 0.0

        if top_v < 0.02:
            answers.append({"choice": "", "state": "blank"})
        elif top_v - sec_v < 0.008 and sec_v > 0.025:
            answers.append({"choice": "", "state": "multi"})
        else:
            answers.append({"choice": CHOICES[best_i], "state": "ok"})

    return answers


def _safe_strip(img, y0: int, y1: int):
    """شريط الاسم بصيغة RGB؛ إن كان فارغًا يُستبدل بأعلى الصفحة."""
    h = img.shape[0]
    y0 = max(0, min(int(y0), h - 1))
    y1 = max(y0 + 1, min(int(y1), h))
    strip = img[y0:y1, :, ::-1]
    if strip.shape[0] < 12:
        strip = img[0 : int(h * 0.25), :, ::-1]
    return np.ascontiguousarray(strip)


def read_sheet(img, num_questions: int = 10, rtl: bool = True):
    """يقرأ ورقة واحدة.

    يرجع: ok، method ("grid" أو "density")، answers (قائمة {choice,state})،
    name_strip، rows (عدد الصفوف المكتشفة في الشبكة).
    state: ok / blank / multi.
    """
    img = _deskew(img)
    h_img, w_img = img.shape[:2]
    default_strip = _safe_strip(img, 0, int(h_img * 0.25))

    grid = find_grid(img, rtl=rtl)
    if grid is None:
        fb_answers = _scan_choice_rows_by_density(img, num_questions=max(num_questions, 1), rtl=rtl)
        has_any = any(a.get("choice") for a in fb_answers)
        return {
            "ok": has_any,
            "method": "density",
            "error": "قراءة تقريبية بكثافة التظليل (لم تُكتشف شبكة الدوائر)" if has_any else "لم يُعثر على تظليل واضح.",
            "answers": fb_answers,
            "name_strip": default_strip,
            "rows": 0,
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
    thr = min(thr, 180)

    bb, gg, rr_ = [img[:, :, i].astype(np.int16) for i in range(3)]
    red = (rr_ - gg > 55) & (rr_ - bb > 45)  # تجاهل علامات القلم الأحمر
    dark = ((gray < thr) & ~red).astype(np.uint8)
    yy, xx = np.ogrid[: gray.shape[0], : gray.shape[1]]

    answers, ratios = [], []
    for row in grid["rows"]:
        vals = []
        for (cx, cy) in row:
            rad = 0.60 * r
            ya, yb = int(cy - rad), int(cy + rad) + 1
            xa, xb = int(cx - rad), int(cx + rad) + 1
            sub = dark[max(ya, 0) : yb, max(xa, 0) : xb]
            m = (
                (yy[max(ya, 0) : yb] - cy) ** 2 + (xx[:, max(xa, 0) : xb] - cx) ** 2
            ) <= rad * rad
            vals.append(float(sub[m].mean()) if m.any() else 0.0)
        ratios.append(vals)
        srt = sorted(range(4), key=lambda k: -vals[k])
        top, sec = vals[srt[0]], vals[srt[1]]
        if top < 0.22:
            answers.append({"choice": "", "state": "blank"})
        elif sec >= 0.42 and (top - sec) < 0.12:
            picks = [CHOICES[k] for k in range(4) if vals[k] >= 0.42]
            answers.append({"choice": "".join(picks), "state": "multi"})
        else:
            answers.append({"choice": CHOICES[srt[0]], "state": "ok"})

    pitch_y = (ys[-1] - ys[0]) / max(len(ys) - 1, 1) if len(ys) > 1 else 3 * r
    name_strip = _safe_strip(img, ys[0] - 4.2 * pitch_y, ys[0] - 1.6 * pitch_y)
    return {
        "ok": True,
        "method": "grid",
        "answers": answers,
        "ratios": ratios,
        "name_strip": name_strip,
        "rows": len(ys),
    }
