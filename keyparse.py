"""قراءة جدول «نموذج الإجابة» الموحد: رقم السؤال، الإجابة الصحيحة، الدرس والمهارة المقاسة.
- ملف Word: يُقرأ النص مباشرة وبدقة كاملة.
- صورة أو PDF: يُكتشف الجدول وتُقرأ خلاياه ببرنامج Tesseract المجاني (عربي وإنجليزي).
المهارة تؤخذ من الجزء الذي بعد النقطتين (الدرس: المهارة)، لأن المهارة ليست اسم الدرس.
"""
import re

import cv2
import numpy as np
from PIL import Image, ImageOps

LETTER = {"A": "A", "B": "B", "C": "C", "D": "D", "أ": "A", "ا": "A", "ب": "B", "ج": "C", "د": "D"}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def clean_skill(t):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    parts = re.split(r"[:：]", t)
    s = parts[-1].strip() if len(parts) > 1 and parts[-1].strip() else t
    return s.strip(" .،-–")


def clean_answer(t):
    t = str(t or "").strip()
    if "مقال" in t:
        return "مقالي"
    for c in t.upper():
        if c in LETTER:
            return LETTER[c]
    return ""


def clean_q(t):
    m = re.search(r"\d+", str(t or "").translate(DIGITS))
    return m.group(0) if m else ""


def _map_columns(headers):
    """يحدد أعمدة: رقم السؤال، الإجابة، المهارة، الدرجة (إن وُجدت) من نصوص العناوين."""
    idx = {}
    for i, h in enumerate(headers):
        h = re.sub(r"\s+", " ", h or "")
        if "رقم" in h and "q" not in idx:
            idx["q"] = i
        elif "الإجابة" in h or "الاجابة" in h:
            idx.setdefault("a", i)
        elif ("المقاسة" in h or "الدرس" in h) and "s" not in idx:
            idx["s"] = i
        elif "المهارة" in h and "مصدر" not in h:
            idx.setdefault("s", i)
        elif "الدرجة" in h:
            idx.setdefault("m", i)
    return idx


def _rows_to_key(rows, idx):
    key = []
    for r in rows:
        get = lambda k: r[idx[k]] if k in idx and idx[k] < len(r) else ""
        q = clean_q(get("q"))
        if not q:
            continue
        m = clean_q(get("m")) if "m" in idx else ""
        key.append(dict(q=q, answer=clean_answer(get("a")), marks=int(m) if m else 1, skill=clean_skill(get("s"))))
    return key


def parse_docx(path):
    from docx import Document
    d = Document(path)
    for t in d.tables:
        cells = [[c.text.strip() for c in row.cells] for row in t.rows]
        if not cells:
            continue
        idx = _map_columns(cells[0])
        if "q" in idx and ("a" in idx or "s" in idx):
            key = _rows_to_key(cells[1:], idx)
            if key:
                return key
    return []


# ---------- الصور وملفات PDF ----------
def _lines(mask, axis, min_frac):
    prof = mask.sum(axis=axis) / 255
    length = mask.shape[axis]
    pos = np.where(prof > min_frac * length)[0]
    groups = []
    for p in pos:
        if groups and p - groups[-1][-1] <= 3:
            groups[-1].append(p)
        else:
            groups.append([p])
    return [int(np.mean(g)) for g in groups]


def _find_table(gray):
    binv = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 10)
    h, w = gray.shape
    hm = cv2.morphologyEx(binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(w // 25, 20), 1)))
    vm = cv2.morphologyEx(binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(h // 60, 15))))
    grid = cv2.dilate(hm | vm, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    x, y, cw, ch = cv2.boundingRect(max(cnts, key=cv2.contourArea))
    if cw < w * 0.3 or ch < h * 0.08:
        return None
    hs = _lines(hm[y:y + ch, x:x + cw], 1, 0.5)
    vs = _lines(vm[y:y + ch, x:x + cw], 0, 0.5)
    if len(hs) < 3 or len(vs) < 3:
        return None
    return x, y, [y + v for v in hs], [x + v for v in vs]


def _ocr(img, lang, cfg):
    import pytesseract
    return pytesseract.image_to_string(img, lang=lang, config=cfg).strip()


def _cell(gray, x0, x1, y0, y1, pad=5):
    c = gray[y0 + pad:y1 - pad, x0 + pad:x1 - pad]
    if c.size == 0:
        return None
    c = cv2.resize(c, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
    _, c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return cv2.copyMakeBorder(c, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


COMMON = {"من", "في", "إلى", "على", "عن", "و", "أو", "مع"}


def _quality(t):
    """كلما قلّت الكلمات المبتورة (حرف أو حرفان) كان النص أوضح."""
    words = re.findall(r"[\u0600-\u06FFA-Za-z]+", t)
    if not words:
        return -99
    bad = sum(1 for w in words if len(w) <= 2 and w not in COMMON)
    return len(words) - 4 * bad


def _skill_text(gray, x0, x1, y0, y1):
    best, bq = "", -99
    for scale in (2.5, 2.0, 3.0):
        c = gray[y0 + 5:y1 - 5, x0 + 5:x1 - 5]
        if c.size == 0:
            break
        c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        _, c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        c = cv2.copyMakeBorder(c, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        for psm in ("6", "7"):
            t = _ocr(c, "ara", "--psm " + psm)
            q = _quality(t)
            if q > bq:
                best, bq = t, q
        if bq > 0 and not any(len(w) <= 2 and w not in COMMON for w in re.findall(r"[\u0600-\u06FF]+", best)):
            break
    return best


def parse_image(pil):
    pil = ImageOps.exif_transpose(pil).convert("RGB")
    if pil.width < 1400:
        k = 1400 / pil.width
        pil = pil.resize((int(pil.width * k), int(pil.height * k)), Image.LANCZOS)
    gray = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2GRAY)
    t = _find_table(gray)
    if not t:
        return []
    _, _, ys, xs = t
    ncol = len(xs) - 1
    header = []
    for c in range(ncol):
        im = _cell(gray, xs[c], xs[c + 1], ys[0], ys[1])
        header.append(_ocr(im, "ara", "--psm 6") if im is not None else "")
    idx = _map_columns(header)
    first = 1
    # إن لم تُقرأ العناوين (أو لم يُكتشف صف العناوين): من اليمين رقم السؤال ثم الإجابة ثم المهارة
    if "q" not in idx:
        idx = {"q": ncol - 1, "a": ncol - 2, "s": ncol - 3}
        first = 0
    rows = []
    for r in range(first, len(ys) - 1):
        row = [""] * ncol
        for k, c in idx.items():
            im = _cell(gray, xs[c], xs[c + 1], ys[r], ys[r + 1])
            if im is None:
                continue
            if k in ("q", "m"):
                row[c] = _ocr(im, "eng", "--psm 7 -c tessedit_char_whitelist=0123456789")
            elif k == "a":
                txt = _ocr(im, "eng", "--psm 10 -c tessedit_char_whitelist=ABCD")
                row[c] = txt or _ocr(im, "ara", "--psm 7")
            else:
                row[c] = _skill_text(gray, xs[c], xs[c + 1], ys[r], ys[r + 1])
        rows.append(row)
    # رقم سؤال لم يُقرأ: يُكمَّل من تسلسل الصفوف
    prev = 0
    for row in rows:
        q = clean_q(row[idx["q"]])
        if not q and any(row[c] for k, c in idx.items() if k != "q"):
            row[idx["q"]] = str(prev + 1)
        prev = int(clean_q(row[idx["q"]]) or prev)
    return _rows_to_key(rows, idx)


def parse_pdf(path):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    for i in range(len(pdf)):
        key = parse_image(pdf[i].render(scale=2.5).to_pil())
        if key:
            return key
    return []


def parse_any(path):
    p = path.lower()
    if p.endswith(".docx"):
        return parse_docx(path)
    if p.endswith(".pdf"):
        return parse_pdf(path)
    return parse_image(Image.open(path))
