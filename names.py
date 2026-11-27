"""قراءة كشف الأسماء من ملف: Excel أو CSV أو Word أو PDF أو صورة (مطبوع)."""
import re

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
SKIP = {"الاسم", "اسم الطالب", "اسم الطالبة", "اسم", "م", "الرقم", "رقم", "كشف", "الصف", "الشعبة", "الفصل",
        "المجموع", "الدرجة", "ملاحظات", "التوقيع", "الحضور"}
AR = re.compile(r"[ء-ي]")


def clean_line(t):
    t = str(t or "").translate(DIGITS)
    t = re.sub(r"^[\s\d.\-–)(|:]+", "", t)
    t = re.sub(r"[\d|_]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-–:،")
    return t


HEAD_WORDS = ("كشف", "الصف", "الفصل", "الشعبة", "مدرسة", "مدارس", "وزارة", "إدارة", "المملكة", "العام", "الدراسي",
              "المادة", "المعلم", "المعلمة", "التاريخ", "الاسم", "اسم الطالب")


def looks_like_name(t):
    if not t or t in SKIP or any(w in t for w in HEAD_WORDS):
        return False
    words = t.split()
    if not 2 <= len(words) <= 6:
        return False
    letters = len(AR.findall(t))
    return letters >= 0.8 * len(t.replace(" ", "")) and letters >= 5


def _from_cells(rows):
    """من جدول: يختار العمود الذي فيه أكثر الأسماء."""
    if not rows:
        return []
    ncol = max(len(r) for r in rows)
    best = []
    for c in range(ncol):
        col = [clean_line(r[c]) for r in rows if c < len(r)]
        names = [x for x in col if looks_like_name(x)]
        if len(names) > len(best):
            best = names
    return best


def from_excel(path):
    import pandas as pd
    out = []
    for _, df in pd.read_excel(path, sheet_name=None, header=None, dtype=str).items():
        rows = df.fillna("").values.tolist()
        names = _from_cells(rows)
        if len(names) > len(out):
            out = names
    return out


def from_csv(path):
    import pandas as pd
    df = pd.read_csv(path, header=None, dtype=str, encoding_errors="ignore").fillna("")
    return _from_cells(df.values.tolist())


def from_docx(path):
    from docx import Document
    d = Document(path)
    best = []
    for t in d.tables:
        names = _from_cells([[c.text for c in r.cells] for r in t.rows])
        if len(names) > len(best):
            best = names
    if best:
        return best
    return [x for x in (clean_line(p.text) for p in d.paragraphs) if looks_like_name(x)]


def from_text(text):
    seen, out = set(), []
    for line in text.splitlines():
        x = clean_line(line)
        if looks_like_name(x) and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def from_image(pil):
    import pytesseract
    from PIL import ImageOps
    pil = ImageOps.exif_transpose(pil).convert("L")
    if pil.width < 1600:
        k = 1600 / pil.width
        pil = pil.resize((int(pil.width * k), int(pil.height * k)))
    return from_text(pytesseract.image_to_string(pil, lang="ara", config="--psm 6"))


def from_pdf(path):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    text = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    names = from_text(text)
    if len(names) >= 3:
        return names
    out = []
    for i in range(len(pdf)):  # ملف ممسوح ضوئيًا: قراءة الصور
        out += [n for n in from_image(pdf[i].render(scale=200 / 72).to_pil()) if n not in out]
    return out


def parse_names_file(path):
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
    from PIL import Image
    return from_image(Image.open(path))
