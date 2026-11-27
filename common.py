"""دوال مشتركة: تطبيع العربية، قراءة الأرقام والحروف، وتصحيح السؤال الواحد.

كل منطق التصحيح في هذا الملف فقط، ويستخدمه التطبيق والتقرير معًا حتى لا تختلف النتائج.
"""
import math
import re
from typing import Dict

CHOICES = ["A", "B", "C", "D"]

# حروف الإجابة المقبولة (إنجليزي / عربي أ ب ج د)
LETTER_MAP = {
    "A": "A", "B": "B", "C": "C", "D": "D",
    "أ": "A", "ا": "A", "إ": "A", "ب": "B", "ج": "C", "د": "D",
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫،", "0123456789..")
AR_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670]")


def normalize_ar(text) -> str:
    """تطبيع الاسم العربي للمقارنة (تشكيل، همزات، ياء، تاء مربوطة، رموز)."""
    t = AR_DIACRITICS.sub("", str(text or "").strip())
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ئ", "ي"), ("ؤ", "و"), ("ة", "ه")):
        t = t.replace(a, b)
    t = re.sub(r"[^\u0600-\u06FF\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def to_num(v, default=None):
    """تحويل نص (بأرقام عربية أو إنجليزية) إلى رقم؛ يرجع default عند الفشل."""
    try:
        s = str(v).translate(DIGITS).strip()
        if s == "" or s.lower() in ("nan", "none"):
            return default
        x = float(s)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def letters(v) -> str:
    """يرجع الحروف المظللة مرتبة ومن دون تكرار، مثل "A" أو "AB". نص فارغ إن لم يوجد."""
    s = str(v or "").strip().upper()
    if s.lower() in ("nan", "none"):
        return ""
    return "".join(sorted({LETTER_MAP[c] for c in s if c in LETTER_MAP}))


def score_question(k: Dict[str, object], given) -> float:
    """الدرجة المكتسبة في سؤال واحد.

    - اختيار من متعدد: تطابق تام فقط. التظليل المتعدد أو الفارغ = صفر.
    - مقالي: الدرجة التي أدخلها المعلم رقمًا، مقيّدة بين 0 ودرجة السؤال.
    """
    marks = to_num(k.get("marks"), 1.0) or 1.0
    if k.get("essay"):
        n = to_num(given)
        if n is None:
            return 0.0
        return float(max(0.0, min(n, marks)))
    expected = letters(k.get("answer"))
    got = letters(given)
    return float(marks) if expected and got == expected else 0.0


def pct_round(v: float) -> int:
    """تقريب لأقرب عدد صحيح (نصف لأعلى)، وليس تقريب البنكر."""
    return int(math.floor(float(v) + 0.5))


def pct1(v: float) -> str:
    """نسبة بخانة عشرية واحدة بالتقريب (نصف لأعلى)."""
    return f"{math.floor(float(v) * 10 + 0.5) / 10:.1f}%"


def num_str(v) -> str:
    v = float(v)
    return f"{int(v)}" if v.is_integer() else f"{v:g}"
