"""قراءة جدول «نموذج التظليل» من صورة ورقة الاختبار دون ذكاء اصطناعي.

الفكرة: نبحث في الصورة عن الدوائر المتشابهة الحجم، ثم نجد الأعمدة المتقاربة
التي تتكرر فيها الدوائر صفًا بعد صف (جدول التظليل)، ثم نقيس نسبة التظليل
داخل كل دائرة. ترتيب الأعمدة في الورقة من اليسار: D C B A ثم عمود الرقم.
"""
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
    """دوائر مرشحة: كل شكل مغلق قريب من الدائرة."""
    h, w = gray.shape
    binv = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, 31, 8)
    cnts, _ = cv2.findContours(binv, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    lo, hi = w * 0.010, w * 0.060
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        if not (lo <= cw <= hi and lo <= ch <= hi):
            continue
        if not 0.75 <= cw / ch <= 1.33:
            continue
        area = cv2.contourArea(c)
        per = cv2.arcLength(c, True)
        if per == 0 or area < 0.4 * cw * ch:
            continue
        circ = 4 * np.pi * area / (per * per)
        if circ < 0.65:
            continue
        out.append((x + cw / 2, y + ch / 2, (cw + ch) / 4))
    # إزالة الدوائر المتداخلة (الحد الداخلي والخارجي لنفس الدائرة)
    out.sort(key=lambda t: -t[2])
    kept = []
    for cx, cy, r in out:
        if all((cx - kx) ** 2 + (cy - ky) ** 2 > (0.6 * kr) ** 2 for kx, ky, kr in kept):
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


def _order(pts):
    pts = np.array(pts, dtype=np.float32).reshape(4, 2)
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.float32([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]])


def _flatten_page(img):
    """إن ظهرت حواف الورقة في الصورة نقصّها ونصحح زاوية التصوير إلى ورقة A4 مستوية."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (7, 7), 0)
    best = None
    for mode in ("otsu", "canny"):
        if mode == "otsu":
            _, b = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        else:
            b = cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((5, 5), np.uint8))
        cnts, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
            a = cv2.contourArea(c)
            if a < 0.25 * w * h or a > 0.985 * w * h:
                continue
            ap = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
            if len(ap) == 4 and cv2.isContourConvex(ap):
                if best is None or a > best[0]:
                    best = (a, ap)
        if best:
            break
    if best is None:
        return img
    src = _order(best[1])
    W = 1654
    H = int(W * 1.4142)
    dst = np.float32([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (W, H),
                               borderValue=(255, 255, 255))


def _deskew(img):
    """تصحيح ميل بسيط اعتمادًا على الخطوط الأفقية الطويلة في الورقة."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    w = gray.shape[1]
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, 120, minLineLength=w // 4, maxLineGap=10)
    if lines is None:
        return img
    angs = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 15:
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
    """يعيد مواقع الخلايا: rows (قائمة صفوف، كل صف 4 مراكز بترتيب A B C D) ونصف القطر."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cs = _circles(gray)
    if len(cs) < 8:
        return None
    r_med = float(np.median([c[2] for c in cs]))
    cs = [c for c in cs if 0.6 * r_med <= c[2] <= 1.6 * r_med]
    best = None
    # نجرب كل حجم دائرة شائع، لأن دوائر الأسئلة (Ⓐ) قد تكون بحجم مختلف
    radii = sorted(set(round(c[2]) for c in cs))
    tried = set()
    for rr in radii:
        sel = [c for c in cs if abs(c[2] - rr) <= max(2, 0.25 * rr)]
        key = tuple(sorted(id(c) for c in sel))
        if len(sel) < 8 or key in tried:
            continue
        tried.add(key)
        r = float(np.median([c[2] for c in sel]))
        cols = _cluster([c[0] for c in sel], 0.7 * r)
        cols = [g for g in cols if len(g) >= 3]
        if len(cols) < 4:
            continue
        xs = [float(np.median(g)) for g in cols]
        # أطول سلسلة أعمدة متجاورة بمسافات متساوية تقريبًا
        for i in range(len(xs) - 3):
            run = [i]
            for j in range(i + 1, len(xs)):
                gap = xs[j] - xs[run[-1]]
                if len(run) == 1:
                    if 1.8 * r <= gap <= 4.5 * r:
                        run.append(j)
                    else:
                        break
                else:
                    ref = xs[run[1]] - xs[run[0]]
                    if abs(gap - ref) <= 0.3 * ref:
                        run.append(j)
                    else:
                        break
            if len(run) < 4:
                continue
            run = run[:5]
            cand_x = [xs[k] for k in run]
            # الصفوف: دوائر قريبة من هذه الأعمدة
            pts = [c for c in sel if min(abs(c[0] - x) for x in cand_x) <= 0.7 * r]
            rows = _cluster([c[1] for c in pts], 0.8 * r)
            rows = [g for g in rows if len(g) >= 3]
            score = len(rows) * len(run)
            if len(rows) >= 2 and (best is None or score > best[0]):
                best = (score, cand_x, [float(np.median(g)) for g in rows], r)
    if best is None:
        return None
    _, cand_x, row_ys, r = best
    # سد الصفوف التي لم تُكتشف دوائرها (تظليل كثيف مثلًا) بالاعتماد على تباعد الصفوف المنتظم
    if len(row_ys) >= 3:
        diffs = np.diff(row_ys)
        pitch = float(np.median(diffs[diffs < 1.5 * np.min(diffs)])) if len(diffs) else 0
        filled = [row_ys[0]]
        for y in row_ys[1:]:
            k = int(round((y - filled[-1]) / pitch)) if pitch else 1
            for t in range(1, k):
                filled.append(filled[-1] + (y - filled[-1]) / (k - t + 1))
            filled.append(y)
        row_ys = filled
    # إن وُجد عمود الرقم (خمسة أعمدة) فهو أقصى اليمين
    bubble_x = cand_x[:4]
    order = sorted(bubble_x)  # من اليسار: D C B A
    abcd = [order[3], order[2], order[1], order[0]]
    rows = [[(x, y) for x in abcd] for y in row_ys]
    return {"rows": rows, "r": r, "pitch": (order[3] - order[0]) / 3}


def read_sheet(img):
    """يقرأ الإجابات. يعيد dict فيه answers (قائمة)، marks (نِسب التظليل)، وصورة خانة الاسم."""
    img = _deskew(_flatten_page(img))
    grid = find_grid(img)
    if grid is None:
        return {"ok": False, "error": "لم يُعثر على جدول التظليل في الصورة."}
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    r = grid["r"]
    ys = [row[0][1] for row in grid["rows"]]
    x0 = int(max(0, min(p[0] for row in grid["rows"] for p in row) - 2 * r))
    x1 = int(min(gray.shape[1], max(p[0] for row in grid["rows"] for p in row) + 2 * r))
    y0 = int(max(0, min(ys) - 2 * r))
    y1 = int(min(gray.shape[0], max(ys) + 2 * r))
    region = gray[y0:y1, x0:x1]
    thr, _ = cv2.threshold(region, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = min(thr, 170)
    bb, gg, rr_ = [img[:, :, i].astype(np.int16) for i in range(3)]
    red = (rr_ - gg > 50) & (rr_ - bb > 40)          # علامات المعلم بالأحمر لا تُحسب تظليلًا
    dark = ((gray < thr) & ~red).astype(np.uint8)
    yy, xx = np.ogrid[:gray.shape[0], :gray.shape[1]]
    answers, ratios = [], []
    for row in grid["rows"]:
        vals = []
        for (cx, cy) in row:
            rad = 0.55 * r
            ya, yb = int(cy - rad), int(cy + rad) + 1
            xa, xb = int(cx - rad), int(cx + rad) + 1
            sub = dark[max(ya, 0):yb, max(xa, 0):xb]
            m = ((yy[max(ya, 0):yb] - cy) ** 2 + (xx[:, max(xa, 0):xb] - cx) ** 2) <= rad * rad
            vals.append(float(sub[m].mean()) if m.any() else 0.0)
        ratios.append(vals)
        srt = sorted(range(4), key=lambda k: -vals[k])
        top, sec = vals[srt[0]], vals[srt[1]]
        if top < 0.30:
            answers.append({"choice": "", "state": "blank"})
        elif sec >= 0.40:
            picks = [CHOICES[k] for k in range(4) if vals[k] >= 0.40]
            answers.append({"choice": "".join(picks), "state": "multi"})
        elif top < 0.45 or top - sec < 0.20:
            answers.append({"choice": CHOICES[srt[0]], "state": "unsure"})
        else:
            answers.append({"choice": CHOICES[srt[0]], "state": "ok"})
    # صورة شريط الاسم: فوق جدول التظليل
    pitch_y = (ys[-1] - ys[0]) / max(len(ys) - 1, 1) if len(ys) > 1 else 3 * r
    ny0 = int(max(0, ys[0] - 4.2 * pitch_y))
    ny1 = int(max(ny0 + 10, ys[0] - 1.6 * pitch_y))
    name_strip = img[ny0:ny1, :, ::-1]
    return {"ok": True, "answers": answers, "ratios": ratios, "name_strip": name_strip, "rows": len(ys)}
