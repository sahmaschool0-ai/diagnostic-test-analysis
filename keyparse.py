"""قراءة جدول «نموذج الإجابة» الموحد (عربي / إنجليزي / مختلط)."""
import re
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image, ImageOps

from common import DIGITS, LETTER_MAP, to_num


def clean_skill(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or t.lower() in ("nan", "none"):
        return ""
    if ":" in t or "：" in t:
        parts = [p.strip() for p in re.split(r"[:：]", t) if p.strip()]
        # تُحذف البادئة فقط إن كانت وسمًا مثل «المهارة:» وليست جزءًا من الاسم (Future: will)
        if len(parts) >= 2 and re.search(r"مهار|skill", parts[0], re.I) and len(parts[-1]) >= 3:
            t = parts[-1]
    return t.strip(" .،-–|")


def clean_answer(text: str) -> str:
    """يستخرج حرف الإجابة (A-D أو أ-ب-ج-د) أو «مقالي».

    لا يؤخذ حرف من داخل كلمة: فـ"Because" أو "الجواب" لا تنتج إجابة،
    بينما "(ب)" و"الإجابة: ج" و"b" تُقرأ صحيحة.
    """
    t = str(text or "").strip()
    if not t or t.lower() in ("nan", "none"):
        return ""
    if "مقال" in t:
        return "مقالي"
    tokens = [x for x in re.split(r"[^A-Za-z\u0600-\u06FF]+", t) if x]
    found = {LETTER_MAP[x.upper()] for x in tokens if len(x) == 1 and x.upper() in LETTER_MAP}
    return found.pop() if len(found) == 1 else ""


def clean_marks(text: str) -> float:
    """درجة السؤال: تقبل الكسور (0.5 / ١٫٥)، والقيمة غير الصالحة أو غير الموجبة = 1."""
    m = re.search(r"\d+(?:\.\d+)?", str(text or "").translate(DIGITS))
    v = to_num(m.group(0)) if m else None
    return float(v) if v and v > 0 else 1.0


def clean_q(text: str) -> str:
    m = re.search(r"\d+", str(text or "").translate(DIGITS))
    return m.group(0) if m else ""


def _map_columns(headers: List[str]) -> Dict[str, int]:
    idx: Dict[str, int] = {}
    for i, h in enumerate(headers):
        norm = re.sub(r"\s+", " ", str(h or "")).strip().lower()
        if not norm:
            continue
        if ("مهارة" in norm or "skill" in norm or "مقاسة" in norm) and "مصدر" not in norm:
            idx.setdefault("s", i)
        elif "درجة" in norm or "mark" in norm or "score" in norm:
            idx.setdefault("m", i)
        elif "إجابة" in norm or "اجابة" in norm or "answer" in norm or re.search(r"\bkey\b", norm):
            idx.setdefault("a", i)
        elif "رقم" in norm or "سؤال" in norm or "question" in norm or norm in ("q", "#", "no", "no."):
            idx.setdefault("q", i)
    return idx


def _rows_to_key(rows: List[List[str]], idx: Dict[str, int]) -> List[Dict[str, object]]:
    key: List[Dict[str, object]] = []
    for r in rows:
        def get_col(k: str) -> str:
            return r[idx[k]] if k in idx and idx[k] < len(r) else ""

        q = clean_q(get_col("q"))
        if not q:
            continue
        marks = clean_marks(get_col("m")) if "m" in idx else 1.0
        key.append({
            "q": q,
            "answer": clean_answer(get_col("a")),
            "marks": marks,
            "skill": clean_skill(get_col("s")),
        })
    return key


def parse_docx(path: str) -> List[Dict[str, object]]:
    from docx import Document

    doc = Document(path)
    for tbl in doc.tables:
        cells = [[c.text.strip() for c in row.cells] for row in tbl.rows]
        if not cells:
            continue
        idx = _map_columns(cells[0])
        if "q" in idx and ("a" in idx or "s" in idx):
            parsed = _rows_to_key(cells[1:], idx)
            if parsed:
                return parsed
    return []


def _lines(mask: np.ndarray, axis: int, min_frac: float) -> List[int]:
    prof = mask.sum(axis=axis) / 255.0
    length = mask.shape[axis]
    pos = np.where(prof > min_frac * length)[0]
    groups: List[List[int]] = []
    for p in pos:
        if groups and p - groups[-1][-1] <= 3:
            groups[-1].append(int(p))
        else:
            groups.append([int(p)])
    return [int(np.mean(g)) for g in groups]


def _find_table(gray: np.ndarray):
    binv = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 10
    )
    h, w = gray.shape
    hm = cv2.morphologyEx(
        binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(w // 25, 20), 1))
    )
    vm = cv2.morphologyEx(
        binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(h // 60, 15)))
    )
    grid = cv2.dilate(hm | vm, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    x, y, cw, ch = cv2.boundingRect(max(cnts, key=cv2.contourArea))
    if cw < w * 0.25 or ch < h * 0.08:
        return None
    hs = _lines(hm[y : y + ch, x : x + cw], 1, 0.45)
    vs = _lines(vm[y : y + ch, x : x + cw], 0, 0.45)
    if len(hs) < 3 or len(vs) < 3:
        return None
    return x, y, [y + v for v in hs], [x + v for v in vs]


def _ocr(img: np.ndarray, lang: str, cfg: str) -> str:
    import pytesseract

    return pytesseract.image_to_string(img, lang=lang, config=cfg).strip()


def _prep_cell(gray: np.ndarray, x0: int, x1: int, y0: int, y1: int, scale: float = 2.5, pad: int = 5):
    c = gray[max(0, y0 + pad) : max(0, y1 - pad), max(0, x0 + pad) : max(0, x1 - pad)]
    if c.size == 0:
        return None
    c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    _, c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return cv2.copyMakeBorder(c, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


def _read_letter(gray: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> str:
    """يقرأ حرف الإجابة A-D من خلية بتصويت عدة محاولات (قياسات وحواف وأنماط مختلفة)."""
    from collections import Counter

    votes: Counter = Counter()
    for scale in (2.0, 3.0, 4.0):
        for pad in (4, 10, 16):
            im = _prep_cell(gray, x0, x1, y0, y1, scale=scale, pad=pad)
            if im is None:
                continue
            for psm in ("10", "7", "13"):
                try:
                    t = re.sub(r"[^A-D]", "", _ocr(im, "eng", f"--psm {psm} -c tessedit_char_whitelist=ABCD").upper())
                except Exception:
                    t = ""
                if t and len(set(t)) == 1:
                    votes[t[0]] += 1
    return votes.most_common(1)[0][0] if votes else ""


def _skill_text_bilingual(gray: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> str:
    candidates: List[str] = []
    for scale in (2.5, 3.0):
        im = _prep_cell(gray, x0, x1, y0, y1, scale=scale, pad=5)
        if im is None:
            continue
        for lang in ("ara+eng", "eng", "ara"):
            for psm in ("6", "7"):
                try:
                    txt = _ocr(im, lang, f"--psm {psm}")
                except Exception:
                    txt = ""
                cleaned = clean_skill(txt)
                if cleaned:
                    candidates.append(cleaned)
    if not candidates:
        return ""

    from collections import Counter

    votes = Counter(c.lower() for c in candidates)

    def score_text(s: str) -> float:
        tokens = re.findall(r"[A-Za-z\u0600-\u06FF]+", s)
        valid = sum(len(tok) for tok in tokens if len(tok) >= 2)
        noise = sum(1 for tok in tokens if len(tok) == 1 and tok.lower() not in ("a", "i", "و"))
        # النص المتفق عليه بين عدة محاولات أولى من نص أطول لكنه فريد (غالبًا ضجيج)
        return 6.0 * votes[s.lower()] + valid - (3.0 * noise)

    return max(candidates, key=score_text)


def parse_image(pil_img: Image.Image) -> List[Dict[str, object]]:
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
    if pil_img.width < 1500:
        k = 1500 / pil_img.width
        pil_img = pil_img.resize((int(pil_img.width * k), int(pil_img.height * k)), Image.LANCZOS)

    gray = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
    table = _find_table(gray)
    if not table:
        return []

    _, _, ys, xs = table
    ncol = len(xs) - 1

    headers = []
    for c in range(ncol):
        im = _prep_cell(gray, xs[c], xs[c + 1], ys[0], ys[1], scale=2.2, pad=4)
        headers.append(_ocr(im, "ara+eng", "--psm 6") if im is not None else "")

    idx = _map_columns(headers)
    first_row = 1
    if "q" in idx and "a" not in idx:
        # رأس عمود الإجابة غير مقروء: هو العمود المجاور لعمود رقم السؤال وليس عمود المهارة
        for cand in (idx["q"] - 1, idx["q"] + 1):
            if 0 <= cand < ncol and cand not in idx.values():
                idx["a"] = cand
                break
    if "q" not in idx:
        idx = {"q": ncol - 1, "a": ncol - 2, "s": ncol - 3}
        first_row = 0

    rows_data: List[List[str]] = []
    for r in range(first_row, len(ys) - 1):
        row = [""] * ncol
        for col_key, col_i in idx.items():
            if col_i < 0 or col_i >= ncol:
                continue
            im = _prep_cell(gray, xs[col_i], xs[col_i + 1], ys[r], ys[r + 1], scale=2.5, pad=5)
            if im is None:
                continue
            if col_key in ("q", "m"):
                row[col_i] = _ocr(im, "eng", "--psm 7 -c tessedit_char_whitelist=0123456789")
            elif col_key == "a":
                row[col_i] = _read_letter(gray, xs[col_i], xs[col_i + 1], ys[r], ys[r + 1])
            elif col_key == "s":
                row[col_i] = _skill_text_bilingual(gray, xs[col_i], xs[col_i + 1], ys[r], ys[r + 1])
        rows_data.append(row)

    prev_q = 0
    for row in rows_data:
        q_val = clean_q(row[idx["q"]])
        if not q_val and any(row[c] for c in range(ncol) if c != idx["q"]):
            row[idx["q"]] = str(prev_q + 1)
        prev_q = int(clean_q(row[idx["q"]]) or prev_q)

    return _rows_to_key(rows_data, idx)


def parse_pdf(path: str) -> List[Dict[str, object]]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    for i in range(len(pdf)):
        parsed = parse_image(pdf[i].render(scale=2.5).to_pil())
        if parsed:
            return parsed
    return []


def parse_any(path: str) -> List[Dict[str, object]]:
    low = path.lower()
    if low.endswith(".docx"):
        return parse_docx(path)
    if low.endswith(".pdf"):
        return parse_pdf(path)
    return parse_image(Image.open(path))
