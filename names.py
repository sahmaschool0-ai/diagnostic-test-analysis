"""قراءة كشف الأسماء من ملف: Excel أو CSV أو Word أو PDF أو صورة."""
from difflib import SequenceMatcher
import re
from typing import List

import cv2
import numpy as np
from PIL import Image, ImageOps

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
SKIP = {
    "الاسم",
    "اسم الطالب",
    "اسم الطالبة",
    "اسم الطالية",
    "اسم",
    "م",
    "الرقم",
    "رقم",
    "كشف",
    "الصف",
    "الشعبة",
    "الفصل",
    "المجموع",
    "الدرجة",
    "ملاحظات",
    "التوقيع",
    "الحضور",
    "الغياب",
}
BAD_PHRASES = {
    "اسم الطالبه",
    "اسم الطالبة",
    "اسم الطالية",
    "اسم الطالب",
    "الاسم",
    "كشف",
    "ملاحظات",
}
AR_CHAR = re.compile(r"[\u0600-\u06FF]")
AR_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670]")

HEAD_WORDS = (
    "كشف",
    "الصف",
    "الفصل",
    "الشعبة",
    "مدرسة",
    "مدارس",
    "وزارة",
    "إدارة",
    "ادارة",
    "المملكة",
    "العام",
    "الدراسي",
    "المادة",
    "المعلم",
    "المعلمة",
    "التاريخ",
    "اسم الطالب",
    "اسم الطالبه",
    "اسم الطالبة",
    "اسم الطالية",
)


def normalize_ar_basic(text: str) -> str:
    """توحيد الحروف العربية وإزالة التشكيل للمقارنة والتنقية."""
    s = AR_DIACRITICS.sub("", str(text or "").strip())
    for a, b in (
        ("أ", "ا"),
        ("إ", "ا"),
        ("آ", "ا"),
        ("ى", "ي"),
        ("ئ", "ي"),
        ("ؤ", "و"),
        ("ة", "ه"),
    ):
        s = s.replace(a, b)
    s = re.sub(r"[^\u0600-\u06FF\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_line(t: str) -> str:
    """تنظيف السطر من الأرقام والرموز وعلامات التصحيح الجانبية."""
    t = str(t or "").translate(DIGITS)
    t = re.sub(r"^[\s\d.\-–)_(|:/*+•▪▫■□]+", "", t)
    t = re.sub(r"[\s\d.\-–)_(|:/*+•▪▫■□]+$", "", t)
    t = re.sub(r"\b[A-Za-z0-9_]+\b", " ", t)
    t = re.sub(r"[^\u0600-\u06FF\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-–:،")
    return t


def looks_like_name(t: str) -> bool:
    """التحقق من أن السطر يبدو كاسم حقيقي وليس عنوانًا أو ضوضاء."""
    if not t:
        return False
    norm = normalize_ar_basic(t)
    if norm in SKIP or norm in BAD_PHRASES or any(w in norm for w in HEAD_WORDS):
        return False
    words = t.split()
    if not (2 <= len(words) <= 6):
        return False
    multi_char_words = [w for w in words if len(w) >= 3]
    if len(multi_char_words) < 2:
        return False
    if any(len(w) > 10 for w in words):
        return False
    ar_letters = len(AR_CHAR.findall(t))
    non_space = len(t.replace(" ", ""))
    return non_space >= 5 and ar_letters >= 0.75 * non_space


def similarity_score(a: str, b: str) -> float:
    """حساب نسبة التشابه بين اسمين بعد التوحيد."""
    ca, cb = normalize_ar_basic(a), normalize_ar_basic(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    seq = SequenceMatcher(None, ca, cb).ratio()
    wa, wb = set(ca.split()), set(cb.split())
    overlap = len(wa & wb) / max(len(wa), len(wb), 1)
    return 0.60 * seq + 0.40 * overlap


def clean_and_deduplicate_names(raw_names: List[str], dup_threshold: float = 0.76) -> List[str]:
    """تنقية الأسماء المستخرجة ودمج التكرارات المتقاربة لنفس الشخص."""
    cleaned: List[str] = []
    for item in raw_names:
        txt = clean_line(item)
        if not looks_like_name(txt):
            continue

        merged = False
        for idx, existing in enumerate(cleaned):
            if similarity_score(txt, existing) >= dup_threshold:
                if len(normalize_ar_basic(txt)) > len(normalize_ar_basic(existing)):
                    cleaned[idx] = txt
                merged = True
                break

        if not merged:
            cleaned.append(txt)

    return cleaned


def _from_cells(rows: List[List[str]]) -> List[str]:
    """من جدول: يختار العمود الذي يحتوي على أكثر الأسماء."""
    if not rows:
        return []
    ncol = max(len(r) for r in rows)
    best: List[str] = []
    for c in range(ncol):
        col = [clean_line(r[c]) for r in rows if c < len(r)]
        names = clean_and_deduplicate_names(col)
        if len(names) > len(best):
            best = names
    return best


def from_excel(path: str) -> List[str]:
    import pandas as pd

    out: List[str] = []
    for _, df in pd.read_excel(path, sheet_name=None, header=None, dtype=str).items():
        rows = df.fillna("").values.tolist()
        names = _from_cells(rows)
        if len(names) > len(out):
            out = names
    return out


def from_csv(path: str) -> List[str]:
    import pandas as pd

    df = pd.read_csv(path, header=None, dtype=str, encoding_errors="ignore").fillna("")
    return _from_cells(df.values.tolist())


def from_docx(path: str) -> List[str]:
    from docx import Document

    d = Document(path)
    best: List[str] = []
    for t in d.tables:
        names = _from_cells([[c.text for c in r.cells] for r in t.rows])
        if len(names) > len(best):
            best = names
    if best:
        return best
    paras = [p.text for p in d.paragraphs]
    return clean_and_deduplicate_names(paras)


def from_text(text: str) -> List[str]:
    lines = str(text or "").splitlines()
    return clean_and_deduplicate_names(lines)


def _deskew_gray(gray: np.ndarray) -> np.ndarray:
    """تعديل ميل الصورة بالاعتماد على الخطوط الأفقية الطويلة."""
    edges = cv2.Canny(gray, 50, 150)
    h, w = gray.shape
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 720, 100, minLineLength=max(w // 5, 80), maxLineGap=12
    )
    if lines is None:
        return gray
    angles = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        ang = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(ang) < 20:
            angles.append(ang)
    if not angles:
        return gray
    med_ang = float(np.median(angles))
    if abs(med_ang) < 0.2:
        return gray
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), med_ang, 1.0)
    return cv2.warpAffine(
        gray, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def _enhance_for_ocr(pil_img: Image.Image) -> np.ndarray:
    im = ImageOps.exif_transpose(pil_img).convert("L")
    w, h = im.size
    if w < 1800:
        scale = 1800.0 / max(w, 1)
        im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    gray = np.array(im)
    gray = _deskew_gray(gray)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(gray)


def from_image(pil: Image.Image) -> List[str]:
    import pytesseract

    proc = _enhance_for_ocr(pil)
    h, w = proc.shape
    raw_candidates: List[str] = []

    for psm in ("6", "4"):
        try:
            txt = pytesseract.image_to_string(proc, lang="ara", config=f"--psm {psm}")
            raw_candidates.extend(txt.splitlines())
        except Exception:
            pass

    slices = [
        proc[0 : int(h * 0.55), 0:w],
        proc[int(h * 0.40) : h, 0:w],
    ]
    for sl in slices:
        if sl.size == 0:
            continue
        try:
            txt = pytesseract.image_to_string(sl, lang="ara", config="--psm 6")
            raw_candidates.extend(txt.splitlines())
        except Exception:
            pass

    return clean_and_deduplicate_names(raw_candidates)


def from_pdf(path: str) -> List[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    text = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    names = from_text(text)
    if len(names) >= 3:
        return names
    out: List[str] = []
    for i in range(len(pdf)):
        for n in from_image(pdf[i].render(scale=220 / 72).to_pil()):
            if n not in out:
                out.append(n)
    return clean_and_deduplicate_names(out)


def parse_names_file(path: str) -> List[str]:
    p = path.lower()
    if p.endswith((".xlsx", ".xls")):
        return from_excel(path)
    if p.endswith(".csv"):
        return from_csv(path)
    if p.endswith(".docx"):
        return from_docx(path)
    if p.endswith(".pdf"):
        return from_pdf(path)
    if p.endswith(".txt"):
        return from_text(open(path, encoding="utf-8", errors="ignore").read())
    return from_image(Image.open(path))
