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


def find_grid(img, rtl: bool = True, num_questions: int = 0):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cs = _circles(gray)
    if len(cs) < 6:
        return None
    # حجم دائرة التظليل الواقعي: نصف قطرها 1.1%–3.2% من عرض الصفحة (يستبعد حروف النص الصغيرة)
    wpx = gray.shape[1]
    cs = [c for c in cs if 0.011 * wpx <= c[2] <= 0.032 * wpx]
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
            nr = min(len(rows), num_questions) if num_questions else len(rows)
            score = nr * len(run) + 0.01 * len(pts)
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
    if num_questions and len(row_ys) > num_questions:
        row_ys = _best_rows(row_ys, num_questions)
    # أكمل الأعمدة: قد يُفوَّت عمود أطرافي (D مثلًا) فيدخل عمود أرقام الأسئلة ①② بدلًا منه
    cand_x = sorted(cand_x)
    if len(cand_x) >= 2:
        d = float(np.median(np.diff(cand_x)))
        allc = cs  # كل الدوائر بالحجم المقبول (الدائرة الفارغة الملاصقة لخطوط الجدول قد تُقرأ بنصف قطر أصغر)
        y_lo, y_hi = min(row_ys) - r, max(row_ys) + r
        def col_hits(x):
            return sum(1 for c in allc if abs(c[0] - x) <= 0.45 * d and y_lo <= c[1] <= y_hi)
        need = max(2, len(row_ys) // 3)
        for _ in range(2):
            if len(cand_x) >= 5:
                break
            left, right = cand_x[0] - d, cand_x[-1] + d
            hl, hr = col_hits(left), col_hits(right)
            if hl >= need and hl >= hr:
                cand_x = [left] + cand_x
            elif hr >= need:
                cand_x = cand_x + [right]
            else:
                break
    # خمسة أعمدة = 4 خيارات + عمود رقم السؤال (يمينًا في الورقة العربية، يسارًا في غيرها)
    if len(cand_x) >= 5:
        cand_x = cand_x[:4] if rtl else cand_x[-4:]
    bubble_x = cand_x[:4]
    order = sorted(bubble_x)
    # rtl=True: الورقة عربية وA في أقصى اليمين؛ وإلا A في أقصى اليسار
    abcd = [order[3], order[2], order[1], order[0]] if rtl else list(order)
    rows = [[(x, y) for x in abcd] for y in row_ys]
    return {"rows": rows, "r": r, "pitch": (order[3] - order[0]) / 3}


def _best_rows(row_ys, n):
    """يختار n صفًا متتالية بأكثر خطوة انتظامًا (يستبعد صف رؤوس الأعمدة D C B A الذي قد يُقرأ دوائر)."""
    ys = list(row_ys)
    pitch = float(np.median(np.diff(ys)))
    best, best_err = ys[:n], None
    for i in range(0, len(ys) - n + 1):
        win = ys[i:i + n]
        err = float(np.sum(np.abs(np.diff(win) - pitch)))
        if best_err is None or err < best_err - 1e-6:
            best, best_err = win, err
    return best


def _safe_strip(img, y0: int, y1: int):
    """شريط الاسم بصيغة RGB؛ إن كان فارغًا يُستبدل بأعلى الصفحة."""
    h = img.shape[0]
    y0 = max(0, min(int(y0), h - 1))
    y1 = max(y0 + 1, min(int(y1), h))
    strip = img[y0:y1, :, ::-1]
    if strip.shape[0] < 12:
        strip = img[0 : int(h * 0.25), :, ::-1]
    return np.ascontiguousarray(strip)


def read_sheet(img, num_questions: int = 10, rtl: bool = True, template=None):
    """يقرأ ورقة واحدة.

    يرجع: ok، method ("grid" أو "none")، answers (قائمة {choice,state})،
    name_strip، rows (عدد الصفوف المكتشفة في الشبكة).
    state: ok / blank / multi.
    """
    img = _deskew(img)
    h_img, w_img = img.shape[:2]
    default_strip = _safe_strip(img, 0, int(h_img * 0.25))

    grid = template if template is not None else find_grid(img, rtl=rtl, num_questions=num_questions)
    if grid is None:
        # لا قراءة تخمينية: الاحتياطي بالكثافة كان يعطي إجابات عشوائية، فنُرجع «تعذرت» والمعلمة تُدخل يدويًا
        return {
            "ok": False,
            "method": "none",
            "error": "لم تُكتشف شبكة الدوائر في هذه الورقة.",
            "answers": [],
            "name_strip": default_strip,
            "rows": 0,
        }

    r = grid["r"]
    ys = [row[0][1] for row in grid["rows"]]
    # الحبر = أغمق قناة لونية: يُحتسب التظليل بأي لون (أسود/أزرق/أحمر/رصاص)
    ink = (255 - img.min(axis=2)).astype(np.float32)
    H, W = ink.shape
    rad = 0.55 * r
    yy, xx = np.mgrid[-int(rad):int(rad) + 1, -int(rad):int(rad) + 1]
    disc = (yy ** 2 + xx ** 2) <= rad * rad

    def fill(cx, cy):
        x0, y0 = int(round(cx)) - int(rad), int(round(cy)) - int(rad)
        if x0 < 0 or y0 < 0 or x0 + disc.shape[1] > W or y0 + disc.shape[0] > H:
            return 0.0
        return float(ink[y0:y0 + disc.shape[0], x0:x0 + disc.shape[1]][disc].mean())

    ratios = [[fill(cx, cy) for (cx, cy) in row] for row in grid["rows"]]
    flat = sorted(v for row in ratios for v in row)
    empty = float(np.median(flat[: max(1, len(flat) // 2)]))   # مستوى الدائرة الفارغة في هذه الورقة
    top_all = float(np.percentile(flat, 95))
    span = max(top_all - empty, 1.0)
    answers = []
    for vals in ratios:
        lv = [(v - empty) / span for v in vals]          # 0 = فارغة، 1 = مظللة بالكامل
        srt = sorted(range(4), key=lambda k: -lv[k])
        top = lv[srt[0]]
        picks = [k for k in range(4) if lv[k] >= max(0.38, 0.55 * top)]
        if top < 0.30:
            answers.append({"choice": "", "state": "blank"})
        elif len(picks) > 1:
            answers.append({"choice": "".join(CHOICES[k] for k in sorted(picks)), "state": "multi"})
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
