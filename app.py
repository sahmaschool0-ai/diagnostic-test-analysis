"""محلل الاختبار – مدارس سهما (Streamlit)"""
import hashlib
import os
import re
import tempfile
from difflib import SequenceMatcher
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st
from PIL import Image

import keyparse
import names as N
import omr
import report as R

st.set_page_config(page_title="محلل الاختبار – مدارس سهما", page_icon="📊", layout="wide")
st.markdown(
    """
<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] { direction: rtl; }
[data-testid="stAppViewContainer"] *:not([data-testid="stIconMaterial"]):not(.material-icons):not(.material-symbols-rounded) {
    font-family: 'Times New Roman', 'Amiri', serif;
}
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { direction: ltr; }
.rule-box {
    border-right: 4px solid #255c43;
    background: #eef6f1;
    padding: 10px 14px;
    border-radius: 6px;
    color: #162620;
    margin-bottom: 12px;
}
.foot { text-align: center; color: #5d6b66; font-size: 14px; line-height: 1.8; margin-top: 30px; }
</style>
""",
    unsafe_allow_html=True,
)

GRADES = {
    "ابتدائي": ["أول", "ثاني", "ثالث", "رابع", "خامس", "سادس"],
    "متوسط": ["أول", "ثاني", "ثالث"],
    "ثانوي": ["أول", "ثاني", "ثالث"],
}
SUBJECTS = ["لغتي", "رياضيات", "علوم", "اللغة الإنجليزية", "فيزياء", "كيمياء", "أحياء", "أخرى"]
TTYPES = ["الاختبار التقويمي ١", "الاختبار التقويمي ٢", "الاختبار التقويمي ٣", "الاختبار التشخيصي", "اختبار نافس"]
SEMS = ["الفصل الدراسي الأول", "الفصل الدراسي الثاني"]
LETTER = {"A": "A", "B": "B", "C": "C", "D": "D", "أ": "A", "ا": "A", "ب": "B", "ج": "C", "د": "D"}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
KCOLS = ["رقم السؤال", "الإجابة", "الدرجة", "المهارة"]
ABSENT_OPT = "— غائبة / غير موجودة بالكشف —"
ss = st.session_state


def letters(v) -> str:
    s = str(v or "").strip().upper()
    return "".join(sorted({LETTER[c] for c in s if c in LETTER}))


def to_num(v, default=None):
    try:
        return float(str(v).translate(DIGITS).strip())
    except (TypeError, ValueError):
        return default


def save_upload(up) -> str:
    d = tempfile.mkdtemp()
    p = os.path.join(d, re.sub(r"[^\w.\-]", "_", up.name) or "file")
    with open(p, "wb") as f:
        f.write(up.getbuffer())
    return p


def fingerprint(ups) -> str:
    ups = ups if isinstance(ups, list) else [ups]
    h = hashlib.md5()
    for u in ups:
        h.update(u.name.encode())
        h.update(str(u.size).encode())
    return h.hexdigest()


def pdf_pages(path: str) -> List[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    d = tempfile.mkdtemp()
    out = []
    for i in range(len(pdf)):
        p = os.path.join(d, f"page{i + 1}.png")
        pdf[i].render(scale=220 / 72).to_pil().save(p)
        out.append(p)
    return out


def normalize_ar(text: str) -> str:
    if not text:
        return ""
    t = re.sub(r"[\u064B-\u065F\u0670]", "", str(text).strip())
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ئ", "ي"), ("ؤ", "و"), ("ة", "ه")):
        t = t.replace(a, b)
    t = re.sub(r"[^\w\s\u0600-\u06FF]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def fuzzy_match_name(raw_name: str, roster: List[str], min_ratio: float = 0.60) -> Optional[str]:
    norm_raw = normalize_ar(raw_name)
    if not norm_raw or not roster:
        return None
    best_name: Optional[str] = None
    best_score = 0.0
    raw_tokens = set(norm_raw.split())
    for cand in roster:
        norm_cand = normalize_ar(cand)
        if not norm_cand:
            continue
        if norm_raw == norm_cand:
            return cand
        ratio = SequenceMatcher(None, norm_raw, norm_cand).ratio()
        cand_tokens = set(norm_cand.split())
        overlap = len(raw_tokens & cand_tokens) / max(len(raw_tokens), 1)
        score = 0.65 * ratio + 0.35 * overlap
        if score > best_score:
            best_score = score
            best_name = cand
    return best_name if best_score >= min_ratio else None


def ocr_name_from_strip(strip_arr) -> str:
    try:
        import pytesseract

        if strip_arr is None:
            return ""
        im = Image.fromarray(strip_arr).convert("L")
        w, h = im.size
        im = im.resize((int(w * 1.8), int(h * 1.8)), Image.Resampling.LANCZOS)
        txt = pytesseract.image_to_string(im, lang="ara", config="--psm 6")
        for line in txt.splitlines():
            cleaned = N.clean_line(line)
            if N.looks_like_name(cleaned):
                return cleaned
    except Exception:
        pass
    return ""


def key_list(df: pd.DataFrame) -> List[Dict[str, object]]:
    key = []
    for _, r in df.iterrows():
        q = str(r.get("رقم السؤال", "") or "").translate(DIGITS).strip()
        if not q or q.lower() in ("nan", "none"):
            continue
        raw = str(r.get("الإجابة", "") or "").strip()
        essay = "مقال" in raw
        skill = str(r.get("المهارة", "") or "").strip()
        key.append(
            dict(
                q=q,
                answer="" if essay else letters(raw)[:1],
                essay=essay,
                marks=to_num(r.get("الدرجة"), 1) or 1,
                skill="" if skill.lower() in ("nan", "none") else skill,
            )
        )
    return key


def score_student_answers(ans_map: Dict[str, str], key_items: List[Dict[str, object]]) -> Dict[str, float]:
    """تصحيح إجابات الورقة المظللة تلقائيًا من مفتاح الإجابة النموذجي."""
    earned: Dict[str, float] = {}
    for k in key_items:
        q_id = str(k["q"])
        marks = float(k.get("marks", 1) or 1)
        given = letters(ans_map.get(q_id, ""))
        if k.get("essay"):
            raw_v = str(ans_map.get(q_id, "") or "").strip()
            earned[q_id] = marks if raw_v and raw_v not in ("0", "0.0", "خطأ") else 0.0
        else:
            expected = str(k.get("answer") or "").strip().upper()
            earned[q_id] = marks if (expected and len(given) == 1 and given == expected) else 0.0
    return earned


st.title("محلل الاختبار – مدارس سهما")
st.caption("ارفع كشف الأسماء ونموذج الإجابة وملف PDF لأوراق الاختبار، وسيتم ربط الأسماء وتصحيح الأوراق المظللة تلقائيًا.")

st.markdown(
    "<div class='rule-box'>"
    "• إذا كان اسم الطالبة <b>غير موجود في كشف الأسماء</b> تُعدّ <b>غائبة</b> تلقائيًا.<br>"
    "• إذا كان الاسم <b>موجودًا في الكشف والورقة مظللة وغير مصححة</b>، يتم <b>تصحيحها تلقائيًا</b> من مفتاح الإجابة النموذجي."
    "</div>",
    unsafe_allow_html=True,
)

st.subheader("١. بيانات الاختبار")
c = st.columns(4)
gender = c[0].radio("القسم", ["بنات", "بنين"], horizontal=True)
stage = c[1].selectbox("المرحلة", list(GRADES))
grade = c[2].selectbox("الصف", GRADES[stage])
sem = c[3].selectbox("الفصل الدراسي", SEMS)
c = st.columns(3)
subject = c[0].selectbox("المادة", SUBJECTS)
subj_other = c[1].text_input("اسم المادة", disabled=subject != "أخرى")
ttype = c[2].selectbox("نوع الاختبار", TTYPES)

st.subheader("٢. كشف الأسماء")
up_names = st.file_uploader(
    "ملف كشف الأسماء (Excel أو Word أو PDF أو صورة)",
    type=["xlsx", "xls", "csv", "docx", "pdf", "png", "jpg", "jpeg", "txt"],
    key="names_up",
)
if up_names and ss.get("names_fp") != fingerprint(up_names):
    with st.spinner("قراءة كشف الأسماء…"):
        try:
            got = N.parse_names_file(save_upload(up_names))
        except Exception:
            got = []
    ss.names_fp = fingerprint(up_names)
    ss.names_df = pd.DataFrame({"الاسم": got}, dtype="str")
    ss.names_ver = ss.get("names_ver", 0) + 1
    if got:
        st.success(f"عدد الأسماء المقروءة: {R.ar(len(got))}.")
    else:
        st.warning("لم تُقرأ أسماء من الملف؛ يمكنك إضافتها يدويًا في الجدول.")

if "names_df" not in ss or not isinstance(ss.names_df, pd.DataFrame):
    ss.names_df = pd.DataFrame({"الاسم": pd.Series([], dtype="str")})
else:
    ss.names_df = ss.names_df.astype({"الاسم": "str"})

names_ed = st.data_editor(
    ss.names_df,
    num_rows="dynamic",
    use_container_width=True,
    hide_index=True,
    key=f"names_ed_{ss.get('names_ver', 0)}",
    column_config={"الاسم": st.column_config.TextColumn("الاسم", required=False)},
)
names = [str(x).strip() for x in names_ed["الاسم"].tolist() if str(x).strip() and str(x) != "None"]

st.subheader("٣. نموذج الإجابة")
up_key = st.file_uploader(
    "ملف نموذج الإجابة (Word أو PDF أو صورة): يُقرأ منه رقم السؤال والإجابة والمهارة",
    type=["docx", "pdf", "png", "jpg", "jpeg"],
    key="key_up",
)
if up_key and ss.get("key_fp") != fingerprint(up_key):
    with st.spinner("قراءة نموذج الإجابة…"):
        try:
            parsed_key = keyparse.parse_any(save_upload(up_key))
        except Exception:
            parsed_key = []
    ss.key_fp = fingerprint(up_key)
    ss.key_ver = ss.get("key_ver", 0) + 1
    if parsed_key:
        ss.key_df = pd.DataFrame(
            [[k["q"], k["answer"], k["marks"], k["skill"]] for k in parsed_key],
            columns=KCOLS,
        )
        st.success(f"عدد الأسئلة المقروءة: {R.ar(len(parsed_key))}.")
    else:
        st.warning("لم يُعثر على جدول كامل في الملف؛ يمكنك إدخال أو تعديل نموذج الإجابة في الجدول.")

if "key_df" not in ss:
    ss.key_df = pd.DataFrame([[str(i), "", 1, ""] for i in range(1, 11)], columns=KCOLS)

st.caption("الإجابة حرف A أو B أو C أو D، أو كلمة «مقالي». المهارة يمكن أن تكون بالعربية أو الإنجليزية.")
key_ed = st.data_editor(
    ss.key_df,
    num_rows="dynamic",
    use_container_width=True,
    hide_index=True,
    key=f"key_ed_{ss.get('key_ver', 0)}",
    column_config={"المهارة": st.column_config.TextColumn("المهارة", required=False)},
)
key = key_list(key_ed)

st.subheader("٤. أوراق الاختبار")
c = st.columns([3, 1])
papers_up = c[0].file_uploader(
    "ملف PDF لأوراق الاختبار (أو صور)",
    type=["pdf", "png", "jpg", "jpeg"],
    accept_multiple_files=True,
    key="papers_up",
)
ppp = c[1].number_input("عدد صفحات الورقة الواحدة", min_value=1, max_value=6, value=1)

if st.button("قراءة وتصحيح الأوراق تلقائيًا", type="primary", disabled=not papers_up):
    if not key:
        st.error("أكمل نموذج الإجابة أولًا.")
    else:
        pages: List[str] = []
        with st.spinner("تجهيز صفحات الاختبار…"):
            for u in papers_up:
                p = save_upload(u)
                pages += pdf_pages(p) if p.lower().endswith(".pdf") else [p]

        sheets = pages[:: int(ppp)]
        mcq = [k for k in key if not k["essay"]]
        bar = st.progress(0.0, text="قراءة وتصحيح الأوراق…")
        rows, strips = [], []

        for i, path in enumerate(sheets):
            bar.progress((i + 1) / len(sheets), text=f"معالجة الورقة {i + 1} من {len(sheets)}")
            cells = {k["q"]: "" for k in key}
            notes: List[str] = []
            strip_img = None

            try:
                res = omr.read_sheet(omr.load_image(path))
            except Exception:
                res = {"ok": False}

            ans = res.get("answers", [])
            for j, k in enumerate(mcq):
                if j < len(ans):
                    cells[k["q"]] = ans[j]["choice"]
            strip_img = res.get("name_strip")
            if strip_img is None:
                im = Image.open(path).convert("RGB")
                strip_img = im.crop((0, 0, im.width, int(im.height * 0.25)))

            if not res.get("ok"):
                notes.append("تمت القراءة المتاحة؛ راجع/أكمل الإجابات ليتم تصحيحها تلقائيًا.")

            detected_raw_name = ocr_name_from_strip(strip_img)
            matched = fuzzy_match_name(detected_raw_name, names)
            if matched is None and i < len(names):
                matched = names[i]
                notes.append("تم الربط حسب ترتيب الكشف.")
            elif matched is None:
                notes.append("الاسم غير موجود في الكشف؛ تُعد غائبة.")

            strips.append(strip_img)
            rows.append(
                {
                    "الورقة": i + 1,
                    "الاسم": matched if matched else ABSENT_OPT,
                    **{f"س{k['q']}": cells[k["q"]] for k in key},
                    "ملاحظات": "؛ ".join(notes) if notes else "مصححة تلقائيًا من مفتاح الإجابة",
                }
            )

        bar.empty()
        ss.review_df = pd.DataFrame(rows)
        ss.strips = strips
        ss.review_ver = ss.get("review_ver", 0) + 1
        ss.pop("out", None)

if "review_df" in ss:
    st.subheader("٥. مراجعة النتائج والتصحيح التلقائي")
    with st.expander("معاينة خانات الأسماء في الأوراق", expanded=False):
        cols = st.columns(2)
        for i, im in enumerate(ss.strips):
            if im is not None:
                cols[i % 2].image(im, caption=f"الورقة {R.ar(i + 1)}", use_container_width=True)

    df = ss.review_df.copy()
    for k in key:
        if f"س{k['q']}" not in df.columns:
            df[f"س{k['q']}"] = ""

    cfg = {
        "الورقة": st.column_config.NumberColumn(disabled=True),
        "الاسم": st.column_config.SelectboxColumn(options=[ABSENT_OPT] + names),
        "ملاحظات": st.column_config.TextColumn(disabled=True),
    }
    rev = st.data_editor(
        df,
        use_container_width=True,
        hide_index=True,
        column_config=cfg,
        key=f"rev_{ss.get('review_ver', 0)}",
    )

    scores: Dict[str, Dict[str, float]] = {}
    student_answers: Dict[str, Dict[str, str]] = {}
    used_names = set()

    for _, r in rev.iterrows():
        nm = str(r.get("الاسم") or "").strip()
        if not nm or nm == ABSENT_OPT or nm not in names or nm in used_names:
            continue
        used_names.add(nm)
        ans_map: Dict[str, str] = {}
        for k in key:
            v = r.get(f"س{k['q']}", "")
            v_str = "" if v is None or str(v).lower() in ("nan", "none") else str(v).strip()
            ans_map[k["q"]] = v_str
        scores[nm] = score_student_answers(ans_map, key)
        student_answers[nm] = ans_map

    stt = R.compute(names, key, scores, student_answers)
    absent_students = stt["absent_names"]

    c1, c2, c3 = st.columns(3)
    c1.metric("إجمالي الكشف", R.ar(len(names)))
    c2.metric("الحاضرات (المصححات)", R.ar(len(stt["T"])))
    c3.metric("الغائبات تلقائيًا", R.ar(len(absent_students)))

    st.subheader("٦. الاعتماد وإصدار التقرير")
    meta = dict(
        gender="F" if gender == "بنات" else "M",
        stage=stage,
        grade=grade,
        subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject,
        ttype=ttype,
        sem=sem,
    )

    sugg_list = R.suggest_actions(stt, meta["gender"]) if (names and key) else []
    acts = st.text_area("الإجراءات المقترحة (إجراء في كل سطر، ويمكن تعديلها)", value="\n".join(sugg_list), height=150)

    if st.button("اعتماد وإصدار التقرير", type="primary", disabled=not (names and key)):
        with st.spinner("إصدار التقرير…"):
            al = [a.strip() for a in acts.splitlines() if a.strip()] or sugg_list
            pdf_bytes = R.build_pdf(meta, stt, al)
            png_pages = R.pdf_to_pngs(pdf_bytes, 2.0)
            ss.out = dict(
                pdf=pdf_bytes,
                docx=R.build_docx(png_pages),
                png=R.build_png(png_pages),
                prev=[p.resize((p.width // 2, p.height // 2)) for p in png_pages],
                base=f"تحليل_{meta['ttype']}_{meta['subject']}_{grade}_{stage}".replace(" ", "_"),
            )

    if "out" in ss:
        o = ss.out
        st.success("تم إصدار التقرير بنجاح.")
        c = st.columns(3)
        c[0].download_button("تحميل PDF", o["pdf"], o["base"] + ".pdf", "application/pdf", use_container_width=True)
        c[1].download_button(
            "تحميل Word",
            o["docx"],
            o["base"] + ".docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )
        c[2].download_button("تحميل صورة", o["png"], o["base"] + ".png", "image/png", use_container_width=True)
        c = st.columns(2)
        for i, im in enumerate(o["prev"]):
            c[i % 2].image(im, caption=f"الصفحة {R.ar(i + 1)}", use_container_width=True)

st.markdown(
    "<div class='foot'>جميع الحقوق محفوظة © مدارس سهما الأهلية – الإشراف الأكاديمي والجودة ١٤٤٨هـ<br>"
    "يُستخدم هذا التطبيق لأغراض تعليمية داخل المدرسة، وتُعالَج الصور لإصدار التقرير فقط ولا يحفظها التطبيق.</div>",
    unsafe_allow_html=True,
)
