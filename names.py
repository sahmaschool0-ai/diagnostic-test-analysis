"""قراءة كشف الأسماء من ملف: Excel أو CSV أو Word أو PDF أو صورة (مطبوعة أو مصوّرة)."""
from difflib import SequenceMatcher
import re
from typing import List

import cv2
import numpy as np
from PIL import Image, ImageOps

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
AR_DIACRITICS = re.compile(r"[\u064B-\u065F\u0
