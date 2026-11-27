import re
from difflib import SequenceMatcher
from typing import List

AR_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670]")
AR_WORD = re.compile(r"[\u0600-\u06FF]+")

BAD_PHRASES = {
    "اسم الطالبه",
    "اسم الطالبة",
    "اسم الطالية",
    "اسم الطالب",
    "الاسم",
    "كشف",
    "ملاحظات",
}


def canonical_name(name: str) -> str:
    """توحيد الحروف والتشكيل لإنتاج مفتاح مقارنة موحد."""
    s = AR_DIACRITICS.sub("", str(name or "").strip())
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


def is_valid_student_name(name: str) -> bool:
    """التحقق من أن السطر اسم حقيقي وليس ضوضاء أو رموز متفرقة."""
    c = canonical_name(name)
    if not c or c in BAD_PHRASES:
        return False
    words = c.split()
    # اسم الطالبة عادة من 2 إلى 5 كلمات واضحة
    if not (2 <= len(words) <= 5):
        return False
    # استبعاد السطور المكونة من حروف أو مقاطع قصيرة جدًا مثل (عي جد ات يبي ون سم)
    meaningful = [w for w in words if len(w) >= 3]
    if len(meaningful) < 2:
        return False
    # استبعاد الكلمات الغريبة الطويلة جدًا (أكثر من 10 أحرف متصلة في الكلمة الواحدة نادرًا ما تكون اسمًا عاديًا)
    if any(len(w) > 10 for w in words):
        return False
    return True


def similarity_score(a: str, b: str) -> float:
    ca, cb = canonical_name(a), canonical_name(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    seq = SequenceMatcher(None, ca, cb).ratio()
    wa, wb = set(ca.split()), set(cb.split())
    overlap = len(wa & wb) / max(len(wa), len(wb), 1)
    return 0.60 * seq + 0.40 * overlap


def clean_and_deduplicate_names(raw_names: List[str], dup_threshold: float = 0.76) -> List[str]:
    """
    تنقية الأسماء المستخرجة ودمج التكرارات لنفس الطالبة
    مع الاحتفاظ بالصياغة الأكثر اكتمالًا ووضوحًا.
    """
    cleaned: List[str] = []
    for item in raw_names:
        txt = re.sub(r"\s+", " ", str(item or "")).strip()
        if not is_valid_student_name(txt):
            continue

        merged = False
        for idx, existing in enumerate(cleaned):
            if similarity_score(txt, existing) >= dup_threshold:
                # نحتفظ بالاسم الأطول/الأكثر وضوحًا (عدد أحرف أكبر)
                if len(canonical_name(txt)) > len(canonical_name(existing)):
                    cleaned[idx] = txt
                merged = True
                break

        if not merged:
            cleaned.append(txt)

    return cleaned
