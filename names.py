"""قراءة كشف الأسماء من ملف: Excel أو CSV أو Word أو PDF أو صورة."""
from difflib import SequenceMatcher
import re
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from common import normalize_ar as normalize_ar_basic

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
SKIP = {
    "الاسم", "اسم الطالب", "اسم الطالبة", "اسم الطالية", "اسم", "م",
    "الرقم", "رقم", "كشف", "الصف", "الشعبة", "الفصل", "المجموع",
    "الدرجة", "ملاحظات", "التوقيع", "الحضور", "الغياب",
}
BAD_PHRASES = {
    "اسم الطالبه", "اسم الطالبة", "اسم الطالية", "اسم الطالب",
    "الاسم", "كشف", "ملاحظات",
}
AR_CHAR = re.compile(r"[\u0600-\u06FF]")

HEAD_WORDS = (
    "كشف", "الصف", "الفصل", "الشعبة", "مدرسة", "مدارس", "وزارة",
    "إدارة", "ادارة", "المملكة", "العام", "الدراسي", "المادة",
    "المعلم", "المعلمة", "التاريخ", "اسم الطالب", "اسم الطالبه",
    "اسم الطالبة", "اسم الطالية",
)

_HEAD_NORM = tuple(normalize_ar_basic(w) for w in HEAD_WORDS)
_SKIP_NORM = {normalize_ar_basic(w) for w in SKIP | BAD_PHRASES}


def _is_header_text(norm: str) -> bool:
    """هل النص عنوان/رأس جدول وليس اسمًا؟ المقارنة على مستوى الكلمات لتفادي رفض أسماء صحيحة."""
    if norm in _SKIP_NORM:
        return True
    words = set(norm.split())
    padded = f" {norm} "
    for h in _HEAD_NORM:
        if " " in h:
            if f" {h} " in padded:
                return True
        elif h in words:
            return True
    return False


def clean_line(t: str) -> str:
    t = str(t or "").translate(DIGITS)
    t = re.sub(r"^[\s\d.\-–)_(|:/*+•▪▫■□]+", "", t)
    t = re.sub(r"[\s\d.\-–)_(|:/*+•▪▫■□]+$", "", t)
    t = re.sub(r"\b[A-Za-z0-9_]+\b", " ", t)
    t = re.sub(r"[^\u0600-\u06FF\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-–:،")
    return t


def looks_like_name(t: str) -> bool:
    if not t:
        return False
    norm = normalize_ar_basic(t)
    if _is_header_text(norm):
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
    ca, cb = normalize_ar_basic(a), normalize_ar_basic(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    seq = SequenceMatcher(None, ca, cb).ratio()
    wa, wb = set(ca.split()), set(cb.split())
    overlap = len(wa & wb) / max(len(wa), len(wb), 1)
    return 0.60 * seq + 0.40 * overlap


def clean_and_deduplicate_names(raw_names: List[str], mode: str = "exact") -> List[str]:
    """تنقية الأسماء.

    mode="none"  : بلا إزالة تكرار (للجداول المنظمة؛ كل صف طالبة).
    mode="exact" : إزالة التكرار الحرفي فقط بعد التطبيع (الافتراضي).
    mode="ocr"   : للقراءة الضوئية المتكررة؛ يدمج فقط القراءات شبه المتطابقة جدًا
                   (فرق حرف واحد تقريبًا) حتى لا تُدمج طالبتان مختلفتان بالخطأ.
    الأسماء المتشابهة غير المتطابقة تُترك للمراجعة اليدوية (انظر find_similar_pairs).
    """
    cleaned: List[str] = []
    seen = set()
    for item in raw_names:
        txt = clean_line(item)
        if not looks_like_name(txt):
            continue
        norm = normalize_ar_basic(txt)
        if mode == "none":
            cleaned.append(txt)
            continue
        if norm in seen:
            continue
        if mode == "ocr":
            merged = False
            for idx, existing in enumerate(cleaned):
                en = normalize_ar_basic(existing)
                same_len = len(norm.split()) == len(en.split())
                if same_len and abs(len(norm) - len(en)) <= 1 and SequenceMatcher(None, norm, en).ratio() >= 0.95:
                    if len(norm) > len(en):
                        cleaned[idx] = txt
                        seen.discard(en)
                        seen.add(norm)
                    merged = True
                    break
            if merged:
                continue
        seen.add(norm)
        cleaned.append(txt)
    return cleaned


def find_similar_pairs(names: List[str], threshold: float = 0.80) -> List[Tuple[str, str]]:
    """أزواج أسماء متشابهة (ليست متطابقة) لتنبيه المعلم؛ لا يُدمج شيء تلقائيًا."""
    out: List[Tuple[str, str]] = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if similarity_score(names[i], names[j]) >= threshold:
                out.append((names[i], names[j]))
    return out


def match_name(raw: str, roster: List[str]) -> Tuple[Optional[str], float]:
    """يطابق الاسم المقروء ضوئيًا مع الكشف. يرجع (الاسم، الدرجة) أو (None، أفضل درجة).

    لا يُقبل التطابق إلا إذا كان واضحًا: درجة كافية وفارق عن ثاني أفضل اسم،
    وإلا تُترك الورقة «غير مربوطة» ليختار المعلم الاسم بنفسه (لا تخمين بالترتيب).
    """
    if not normalize_ar_basic(raw) or not roster:
        return None, 0.0
    scored = sorted(((similarity_score(raw, c), c) for c in roster), reverse=True)
    best, best_name = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best >= 0.999:
        return best_name, best
    if best >= 0.66 and (best - second) >= 0.06:
        return best_name, best
    return None, best


def _from_cells(rows: List[List[str]]) -> List[str]:
    if not rows:
        return []
    ncol = max(len(r) for r in rows)
    best: List[str] = []
    for c in range(ncol):
        col = [clean_line(r[c]) for r in rows if c < len(r)]
        names = clean_and_deduplicate_names(col, mode="none")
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

    df = None
    for enc in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            df = pd.read_csv(path, header=None, dtype=str, encoding=enc).fillna("")
            break
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    if df is None:
        return []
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
    return clean_and_deduplicate_names([p.text for p in d.paragraphs])


def from_text(text: str) -> List[str]:
    # الفاصل: سطر لكل اسم، أو العلامة / بين الأسماء (ويمكن الجمع بينهما)
    parts = re.split(r"[\r\n/\\]+", str(text or ""))
    return clean_and_deduplicate_names(parts, mode="none")


def _deskew_gray(gray: np.ndarray) -> np.ndarray:
    edges = cv2.Canny(gray, 50, 150)
    h, w = gray.shape
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, 100, minLineLength=max(w // 5, 80), maxLineGap=12)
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
    return cv2.warpAffine(gray, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _enhance_for_ocr(pil_img: Image.Image) -> np.ndarray:
    im = ImageOps.exif_transpose(pil_img).convert("L")
    w, h = im.size
    if w < 1800:
        scale = 1800.0 / max(w, 1)
        im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    gray = _deskew_gray(np.array(im))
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

    for sl in (proc[0 : int(h * 0.55), 0:w], proc[int(h * 0.40) : h, 0:w]):
        if sl.size == 0:
            continue
        try:
            txt = pytesseract.image_to_string(sl, lang="ara", config="--psm 6")
            raw_candidates.extend(txt.splitlines())
        except Exception:
            pass

    return clean_and_deduplicate_names(raw_candidates, mode="ocr")


def claude_roster(pil: Image.Image) -> List[str]:
    """يقرأ كشف الأسماء من صورة بنموذج Claude (دقيق مع الصور والخط اليدوي). يتطلب ANTHROPIC_API_KEY."""
    import base64
    import io
    import json
    import os

    import anthropic

    buf = io.BytesIO()
    ImageOps.exif_transpose(pil).convert("RGB").save(buf, "JPEG", quality=92)
    b64 = base64.standard_b64encode(buf.getvalue()).decode()
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.environ.get("SAHMA_VISION_MODEL", "claude-opus-5-5"),
        max_tokens=2000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
            {"type": "text", "text": (
                "هذه صورة كشف أسماء طالبات. استخرج الأسماء بالترتيب كما هي مكتوبة (بالعربية) دون ترقيم "
                "ودون علامات هامشية. أجب بـ JSON فقط: {\"names\": [\"...\"]}"
            )},
        ]}],
    )
    txt = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    m = re.search(r"\{.*\}", txt, re.S)
    data = json.loads(m.group(0)) if m else {}
    return clean_and_deduplicate_names([str(x) for x in data.get("names", [])], mode="none")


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
    return clean_and_deduplicate_names(out, mode="ocr")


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
    img = Image.open(path)
    import os

    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            got = claude_roster(img)
            if got:
                return got
        except Exception:  # noqa: BLE001
            pass
    return from_image(img)
