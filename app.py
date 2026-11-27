"""محلل الاختبار – مدارس سهما
يقرأ جدول «نموذج التظليل» من صور أوراق الاختبار، ثم يحلل النتائج حسب المهارة والسؤال
ويصدر التقرير PDF وWord وصورة. مجاني بالكامل ولا يستخدم أي خدمة مدفوعة.
"""
import os
import re
import tempfile

import pandas as pd
import streamlit as st

import keyparse
import omr
import report as R

GRADES = {
    "ابتدائي": ["أول", "ثاني", "ثالث", "رابع", "خامس", "سادس"],
    "متوسط": ["أول", "ثاني", "ثالث"],
    "ثانوي": ["أول", "ثاني", "ثالث"],
}
SUBJECTS = ["لغتي", "رياضيات", "علوم", "اللغة الإنجليزية", "فيزياء", "كيمياء", "أحياء", "أخرى"]
TTYPES = [
    "الاختبار التقويمي ١",
    "الاختبار التقويمي ٢",
    "الاختبار التقويمي ٣",
    "الاختبار التشخيصي",
    "اختبار نافس",
]
SEMS = ["الفصل الدراسي الأول", "الفصل الدراسي الثاني"]
LETTER = {
    "A": "A", "B": "B", "C": "C", "D": "D",
    "أ": "A", "ا": "A", "ب": "B", "ج": "C", "د": "D",
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
KEY_COLS = ["رقم السؤال", "الإجابة (A-D أو مقالي)", "الدرجة", "المهارة"]


def letters(v):
    s = str(v or "").strip().upper()
    return "".join(sorted({LETTER[c] for c in s if c in LETTER}))


def to_num(v, default=None):
    try:
        return float(str(v).translate(DIGITS).strip())
    except (TypeError, ValueError):
        return default


def parse_names(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^[\s\d٠-٩.\-–)]+", "", line).strip()
        if line:
            out.append(line)
    return out


def parse_key(df):
    key = []
    if df is None:
        return key
    for _, row in pd.DataFrame(df).iterrows():
        vals = list(row.values) + [""] * 4
        q = str(vals[0] if vals[0] is not None else "").translate(DIGITS).strip()
        if not q or q.lower() == "nan":
            continue
        raw = str(vals[1] if vals[1] is not None else "")
        essay = "مقال" in raw
        marks = to_num(vals[2], 1) or 1
        skill = str(vals[3] or "").strip()
        key.append(
            dict(
                q=q,
                answer="" if essay else letters(raw)[:1],
                essay=essay,
                marks=marks,
                skill="" if skill.lower() == "nan" else skill,
            )
        )
    return key


def default_key(n):
    n = int(to_num(n, 10) or 10)
    return pd.DataFrame([[str(i), "", 1, ""] for i in range(1, n + 1)], columns=KEY_COLS)


def pdf_pages(path):
    """صفحات ملف PDF كصور مؤقتة."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    out = []
    d = tempfile.mkdtemp()
    for i in range(len(pdf)):
        p = os.path.join(d, f"page{i + 1}.png")
        pdf[i].render(scale=200 / 72).to_pil().save(p)
        out.append(p)
    return out


def save_uploaded_files(uploaded_files):
    """حفظ ملفات Streamlit المرفوعة مؤقتاً وإرجاع مساراتها."""
    saved = []
    if not uploaded_files:
        return saved
    if not isinstance(uploaded_files, list):
        uploaded_files = [uploaded_files]
    d = tempfile.mkdtemp()
    for idx, uf in enumerate(uploaded_files):
        if uf is None:
            continue
        if isinstance(uf, str):
            saved.append(uf)
            continue
        safe_name = os.path.basename(uf.name) or f"file_{idx}"
        p = os.path.join(d, f"{idx}_{safe_name}")
        with open(p, "wb") as fh:
            fh.write(uf.getbuffer())
        saved.append(p)
    return saved


def to_pages(files):
    paths = []
    for path in save_uploaded_files(files):
        paths.extend(pdf_pages(path) if path.lower().endswith(".pdf") else [path])
    return paths


def ar_list(xs):
    return "، ".join(R.ar(x) for x in xs)


def read_key_file(uploaded_file, current_df):
    """قراءة نموذج الإجابة الموحد (Word أو PDF أو صورة): رقم السؤال والإجابة والمهارة."""
    paths = save_uploaded_files(uploaded_file)
    if not paths:
        return current_df, "ارفع ملف نموذج الإجابة أولًا."
    path = paths[0]
    try:
        key = keyparse.parse_any(path)
    except Exception:
        key = []
    if not key:
        return current_df, "لم يُعثر على جدول نموذج الإجابة في الملف. تأكد أن الجدول ظاهر كاملًا، أو اكتب النموذج في الجدول."
    rows = [[k["q"], k["answer"], k["marks"], k["skill"]] for k in key]
    miss = [k["q"] for k in key if not k["answer"]]
    msg = f"عدد الأسئلة المقروءة من نموذج الإجابة: {R.ar(len(key))}. راجع الإجابات والمهارات في الجدول قبل المتابعة."
    if miss:
        msg += " لم تُقرأ إجابة السؤال: " + ar_list(miss) + "، فاكتبها في الجدول."
    if not path.lower().endswith(".docx"):
        msg += " القراءة من الصور قد تخطئ في حرف أو كلمة، فراجع المهارات بدقة."
    return pd.DataFrame(rows, columns=KEY_COLS), msg


def read_key_image(uploaded_file, key_df):
    """قراءة الإجابات الصحيحة من ورقة إجابة مظللة بالإجابات الصحيحة (ورقة المعلم)."""
    paths = save_uploaded_files(uploaded_file)
    if not paths:
        return key_df, "ارفع صورة ورقة الإجابة النموذجية أولًا."
    path = to_pages([paths[0]])[0]
    try:
        res = omr.read_sheet(omr.load_image(path))
    except Exception:
        res = {"ok": False, "error": "تعذّر فتح الصورة."}
    if not res["ok"]:
        return key_df, res["error"] + " أعد التصوير، أو اكتب الإجابات في الجدول."
    df = pd.DataFrame(key_df) if key_df is not None else default_key(0)
    df = df.reindex(columns=KEY_COLS)
    ans = res["answers"]
    last = max((i for i, a in enumerate(ans) if a["choice"]), default=-1)
    rows = [r for r in df.values.tolist() if str(r[0]).strip() and str(r[0]).lower() != "nan"]
    mcq_idx = [i for i, r in enumerate(rows) if "مقال" not in str(r[1] or "")]
    while len(mcq_idx) < last + 1:
        rows.append([str(len(rows) + 1), "", 1, ""])
        mcq_idx.append(len(rows) - 1)
    unclear = []
    for j in range(last + 1):
        a = ans[j]
        rows[mcq_idx[j]][1] = a["choice"] if a["state"] == "ok" else ""
        if a["state"] != "ok":
            unclear.append(rows[mcq_idx[j]][0])
    msg = f"عدد الأسئلة المقروءة من ورقة الإجابة النموذجية: {R.ar(last + 1)}. اكتب المهارة لكل سؤال."
    if unclear:
        msg += " لم تتضح إجابة السؤال: " + ar_list(unclear) + "، فاكتبها في الجدول."
    return pd.DataFrame(rows, columns=KEY_COLS), msg


# ---------- الخطوة ١: قراءة الأوراق ----------
def read_papers(uploaded_files, ppp, names_text, key_df, progress_bar=None, status_text=None):
    names = parse_names(names_text)
    key = parse_key(key_df)
    if not uploaded_files:
        return pd.DataFrame(), [], "ارفع ملف PDF للأوراق المصححة أولًا."
    try:
        pages = to_pages(uploaded_files)
    except Exception:
        return pd.DataFrame(), [], "تعذّر فتح الملف. تأكد أنه ملف PDF أو صور."
    ppp = max(1, int(to_num(ppp, 1) or 1))
    paper_pages = pages[::ppp]
    if not key:
        return pd.DataFrame(), [], "أكمل نموذج الإجابة أولًا."
    mcq = [k for k in key if not k["essay"]]
    cols = ["الورقة", "رقم الطالب في الكشف", "الاسم"] + [f"س{k['q']}" for k in key] + ["ملاحظات"]
    rows, gallery = [], []
    total = len(paper_pages)
    for i, path in enumerate(paper_pages):
        if progress_bar is not None:
            progress_bar.progress((i + 1) / max(1, total))
        if status_text is not None:
            status_text.caption(f"قراءة الورقة {i + 1} من {total}")
        num = i + 1 if i < len(names) else ""
        name = names[i] if i < len(names) else ""
        cells = {k["q"]: "" for k in key}
        notes = []
        try:
            res = omr.read_sheet(omr.load_image(path))
        except Exception:
            res = {"ok": False, "error": "تعذّر فتح الصورة."}
        if not res["ok"]:
            notes.append(res["error"] + " أدخل الإجابات يدويًا أو أعد التصوير.")
            from PIL import Image, ImageOps

            try:
                im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
                im.thumbnail((900, 900))
                gallery.append((im, f"الورقة {R.ar(i + 1)}: {name or 'بلا اسم'}"))
            except Exception:
                pass
        else:
            ans = res["answers"]
            blank, multi, unsure = [], [], []
            for j, k in enumerate(mcq):
                if j >= len(ans):
                    continue
                a = ans[j]
                cells[k["q"]] = a["choice"]
                if a["state"] == "blank":
                    blank.append(k["q"])
                elif a["state"] == "multi":
                    multi.append(k["q"])
                elif a["state"] == "unsure":
                    unsure.append(k["q"])
            if len(ans) < len(mcq):
                notes.append(f"قرأ البرنامج {R.ar(len(ans))} صفوف فقط من جدول التظليل.")
            if blank:
                notes.append("بلا تظليل: " + ar_list(blank))
            if multi:
                notes.append("تظليل مزدوج: " + ar_list(multi))
            if unsure:
                notes.append("تظليل غير واضح، راجعه: " + ar_list(unsure))
            gallery.append((res["name_strip"], f"الورقة {R.ar(i + 1)}: {name or 'حدّد الاسم'}"))
        rows.append([i + 1, num, name] + [cells[k["q"]] for k in key] + ["؛ ".join(notes)])
    df = pd.DataFrame(rows, columns=cols)
    msg = (
        f"عدد الأوراق المقروءة: {R.ar(len(paper_pages))}. راجع الجدول: كل ورقة رُبطت بالاسم الذي في نفس ترتيبها في الكشف. "
        "قارن صورة الاسم بالاسم في الجدول، وصحّح «رقم الطالب في الكشف» إن اختلف."
    )
    if len(paper_pages) != len(names):
        msg += f" عدد الأوراق ({R.ar(len(paper_pages))}) لا يساوي عدد الأسماء ({R.ar(len(names))})، ومن لا ورقة له يُعدّ غائبًا."
    return df, gallery, msg


# ---------- الخطوة ٢: التقرير ----------
def make_report(
    gender, stage, grade, subject, subj_other, ttype, sem,
    names_text, key_df, review_df, actions_text, reviewed,
):
    issues = []
    names = parse_names(names_text)
    key = parse_key(key_df)
    unclear = [n for n in names if "?" in n or "؟" in n]
    if not names:
        issues.append("لا توجد أسماء في الكشف.")
    if unclear:
        issues.append("أسماء غير واضحة تحتاج توضيحًا قبل الإصدار: " + "، ".join(unclear))
    if len(set(names)) != len(names):
        issues.append("يوجد اسم مكرر في الكشف.")
    if not key:
        issues.append("لا يوجد نموذج إجابة.")
    if any(not k["skill"] for k in key):
        issues.append("أسئلة بلا مهارة في نموذج الإجابة.")
    nokey = [k["q"] for k in key if not k["essay"] and not k["answer"]]
    if nokey:
        issues.append("أدخل الإجابة الصحيحة (A أو B أو C أو D) في نموذج الإجابة للسؤال: " + ar_list(nokey))
    df = pd.DataFrame(review_df) if review_df is not None else pd.DataFrame()
    scores, used = {}, {}
    if df.empty or "رقم الطالب في الكشف" not in df.columns:
        issues.append("اقرأ الأوراق أولًا.")
    else:
        for _, row in df.iterrows():
            paper = R.ar(int(to_num(row.get("الورقة"), 0) or 0))
            n = to_num(row.get("رقم الطالب في الكشف"))
            if n is None or not n.is_integer() or not 1 <= n <= len(names):
                issues.append(f"الورقة {paper}: رقم الطالب في الكشف غير صحيح.")
                continue
            name = names[int(n) - 1]
            if name in used:
                issues.append(f"الورقتان {used[name]} و{paper} مربوطتان بالاسم نفسه: {name}.")
                continue
            used[name] = paper
            sc, empty = {}, 0
            for k in key:
                v = row.get(f"س{k['q']}", "")
                v = "" if v is None or str(v).lower() == "nan" else v
                if not k["essay"]:
                    sc[k["q"]] = k["marks"] if k["answer"] in letters(v) else 0
                    empty += letters(v) == ""
                else:
                    x = to_num(v)
                    if x is None:
                        issues.append(f"الورقة {paper}: درجة السؤال المقالي {R.ar(k['q'])} غير مدخلة.")
                        x = 0
                    sc[k["q"]] = min(max(x, 0), k["marks"])
            if key and empty == sum(1 for k in key if not k["essay"]) and empty:
                issues.append(f"الورقة {paper}: لا توجد إجابات مقروءة؛ أدخلها يدويًا أو احذف السطر.")
            scores[name] = sc
        if not scores:
            issues.append("لا توجد درجات.")
    if not reviewed:
        issues.append("أكّد مراجعة الأسماء والدرجات مع كشف الدرجات بالتأشير على مربع المراجعة.")
    if issues:
        return "### لا يصدر التقرير قبل معالجة ما يلي\n" + "\n".join("- " + x for x in issues), None, []

    meta = dict(
        gender="F" if gender == "بنات" else "M",
        stage=stage,
        grade=grade,
        subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject,
        ttype=ttype,
        sem=sem,
    )
    st = R.compute(names, key, scores)
    acts = [a.strip() for a in (actions_text or "").splitlines() if a.strip()] or R.suggest_actions(st, meta["gender"])
    pdf = R.build_pdf(meta, st, acts)
    pages = R.pdf_to_pngs(pdf, 2.0)
    base = f"تحليل_{meta['ttype']}_{meta['subject']}_{grade}_{stage}".replace(" ", "_")
    out = tempfile.mkdtemp()
    artifacts = {}
    for ext, data in (("pdf", pdf), ("docx", R.build_docx(pages)), ("png", R.build_png(pages))):
        p = os.path.join(out, f"{base}.{ext}")
        with open(p, "wb") as fh:
            fh.write(data)
        artifacts[ext] = (f"{base}.{ext}", data, p)
    preview = [p.resize((p.width // 2, p.height // 2)) for p in pages]
    return "✓ صدر التقرير. حمّل الملف المناسب.", artifacts, preview


def suggest(names_text, key_df, review_df, gender):
    """اقتراح الإجراءات ليعدّلها المعلم قبل الإصدار."""
    names = parse_names(names_text)
    key = parse_key(key_df)
    df = pd.DataFrame(review_df) if review_df is not None else pd.DataFrame()
    scores = {}
    if not df.empty and "رقم الطالب في الكشف" in df.columns:
        for _, row in df.iterrows():
            n = to_num(row.get("رقم الطالب في الكشف"))
            if n and n.is_integer() and 1 <= n <= len(names):
                scores[names[int(n) - 1]] = {
                    k["q"]: (
                        min(max(to_num(row.get(f"س{k['q']}"), 0) or 0, 0), k["marks"])
                        if k["essay"]
                        else (k["marks"] if k["answer"] and k["answer"] in letters(row.get(f"س{k['q']}", "")) else 0)
                    )
                    for k in key
                }
    if not key or not scores:
        return ""
    return "\n".join(R.suggest_actions(R.compute(names, key, scores), "F" if gender == "بنات" else "M"))


st.set_page_config(page_title="محلل الاختبار – مدارس سهما", layout="wide")

st.markdown(
    """
    <style>
    .stApp { direction: rtl; font-family: 'Times New Roman', 'Amiri', serif; }
    .note { border-right: 4px solid #b3261e; background: #fbe9e7; padding: 10px 14px; border-radius: 6px; color: #1c2a26; margin-bottom: 12px; }
    .foot { text-align: center; color: #5d6b66; font-size: 14px; line-height: 1.8; margin-top: 24px; }
    [data-testid="stDataFrame"] { direction: ltr; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "key_df" not in st.session_state:
    st.session_state.key_df = default_key(10)
if "key_msg" not in st.session_state:
    st.session_state.key_msg = ""
if "review_df" not in st.session_state:
    st.session_state.review_df = pd.DataFrame()
if "gallery" not in st.session_state:
    st.session_state.gallery = []
if "read_msg" not in st.session_state:
    st.session_state.read_msg = ""
if "actions_text" not in st.session_state:
    st.session_state.actions_text = ""
if "report_status" not in st.session_state:
    st.session_state.report_status = ""
if "report_artifacts" not in st.session_state:
    st.session_state.report_artifacts = None
if "report_preview" not in st.session_state:
    st.session_state.report_preview = []

st.title("محلل الاختبار – مدارس سهما")
st.caption("يقرأ جدول «نموذج التظليل» من صور الأوراق، ويحلل النتائج حسب المهارة والسؤال، ويصدر التقرير من صفحتين.")

# ١. بيانات الاختبار
st.subheader("١. بيانات الاختبار")
c1, c2, c3, c4 = st.columns(4)
with c1:
    gender = st.radio("القسم", ["بنات", "بنين"], index=0, horizontal=True)
with c2:
    stage = st.selectbox("المرحلة", list(GRADES), index=0)
with c3:
    grade = st.selectbox("الصف", GRADES[stage], index=0)
with c4:
    sem = st.selectbox("الفصل الدراسي", SEMS, index=0)

c5, c6, c7 = st.columns(3)
with c5:
    subject = st.selectbox("المادة", SUBJECTS, index=0)
with c6:
    subj_other = st.text_input("اسم المادة (إن اخترت «أخرى»)")
with c7:
    ttype = st.selectbox("نوع الاختبار", TTYPES, index=0)

st.divider()

# ٢. كشف الأسماء ونموذج الإجابة
st.subheader("٢. كشف الأسماء ونموذج الإجابة")
names_text = st.text_area(
    "أسماء الصف بترتيب الكشف (اسم في كل سطر)",
    height=180,
    placeholder="الصق الأسماء هنا",
)

q_col1, q_col2 = st.columns([1, 3])
with q_col1:
    qcount = st.number_input("عدد الأسئلة", min_value=1, max_value=200, value=10, step=1)
with q_col2:
    st.write("")
    if st.button("إنشاء جدول الأسئلة"):
        st.session_state.key_df = default_key(qcount)

st.caption("نموذج الإجابة: المهارة مهارة حقيقية لا اسم درس، والأسئلة التي تقيس الشيء نفسه تأخذ اسم المهارة نفسه")
edited_key = st.data_editor(
    st.session_state.key_df,
    num_rows="dynamic",
    use_container_width=True,
    key="key_editor",
)
st.session_state.key_df = edited_key

kf_col1, kf_col2 = st.columns([3, 1])
with kf_col1:
    key_file = st.file_uploader(
        "نموذج الإجابة (Word أو PDF أو صورة): يُقرأ منه رقم السؤال والإجابة والمهارة",
        type=["docx", "pdf", "png", "jpg", "jpeg", "webp"],
    )
with kf_col2:
    st.write("")
    if st.button("قراءة نموذج الإجابة"):
        new_df, msg = read_key_file(key_file, st.session_state.key_df)
        st.session_state.key_df = new_df
        st.session_state.key_msg = msg
        st.rerun()

ki_col1, ki_col2 = st.columns([3, 1])
with ki_col1:
    key_img = st.file_uploader(
        "أو صورة ورقة إجابة مظللة بالإجابات الصحيحة (للإجابات فقط)",
        type=["pdf", "png", "jpg", "jpeg", "webp"],
    )
with ki_col2:
    st.write("")
    if st.button("قراءة الإجابات من ورقة التظليل"):
        new_df, msg = read_key_image(key_img, st.session_state.key_df)
        st.session_state.key_df = new_df
        st.session_state.key_msg = msg
        st.rerun()

if st.session_state.key_msg:
    st.info(st.session_state.key_msg)

st.divider()

# ٣. الأوراق المصححة
st.subheader("٣. الأوراق المصححة")
st.write("ارفع **ملف PDF واحدًا** فيه كل الأوراق **بنفس ترتيب كشف الأسماء** (أو صورًا بالترتيب).")
f_col1, f_col2 = st.columns([3, 1])
with f_col1:
    files = st.file_uploader(
        "ملف PDF للأوراق المصححة",
        type=["pdf", "png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
    )
with f_col2:
    ppp = st.number_input("عدد صفحات الورقة الواحدة في الملف", min_value=1, max_value=50, value=1, step=1)

if st.button("قراءة الأوراق", type="primary"):
    pbar = st.progress(0.0)
    st_cap = st.empty()
    rev_df, gal, r_msg = read_papers(files, ppp, names_text, st.session_state.key_df, pbar, st_cap)
    st.session_state.review_df = rev_df
    st.session_state.gallery = gal
    st.session_state.read_msg = r_msg

if st.session_state.read_msg:
    st.info(st.session_state.read_msg)

st.divider()

# ٤. المراجعة قبل الإصدار
st.subheader("٤. المراجعة قبل الإصدار")
st.markdown(
    "<div class='note'><b>ملاحظة مهمة قبل التحميل:</b> تُراجَع الأسماء والدرجات المقروءة مع كشف الدرجات الورقي سطرًا سطرًا. "
    "وأي اسم غير واضح الخط يُوضَّح أولًا، ولا يصدر التقرير قبل توضيحه.</div>",
    unsafe_allow_html=True,
)

if st.session_state.gallery:
    st.caption("خانة الاسم في كل ورقة")
    g_cols = st.columns(2)
    for idx, (img, cap) in enumerate(st.session_state.gallery):
        with g_cols[idx % 2]:
            st.image(img, caption=cap, use_container_width=True)

if not st.session_state.review_df.empty:
    st.caption("الإجابات المقروءة: يمكن تعديل أي خانة. أسئلة الاختيار بحرف (A B C D)، والمقالي بالدرجة")
    edited_review = st.data_editor(
        st.session_state.review_df,
        num_rows="dynamic",
        use_container_width=True,
        key="review_editor",
    )
    st.session_state.review_df = edited_review
else:
    st.caption("ستظهر هنا جدول الإجابات المقروءة بعد الضغط على «قراءة الأوراق».")

st.divider()

# ٥. التقرير
st.subheader("٥. التقرير")
if st.button("اقتراح الإجراءات"):
    st.session_state.actions_text = suggest(names_text, st.session_state.key_df, st.session_state.review_df, gender)

actions = st.text_area(
    "الإجراءات المقترحة (إجراء في كل سطر، ويمكن تعديلها؛ إن تُركت فارغة تُقترح تلقائيًا)",
    value=st.session_state.actions_text,
    height=130,
)
st.session_state.actions_text = actions

reviewed = st.checkbox("راجعتُ الأسماء والدرجات مع كشف الدرجات، وكل الأسماء واضحة.")

if st.button("إصدار التقرير", type="primary"):
    status_txt, artifacts, prev_imgs = make_report(
        gender, stage, grade, subject, subj_other, ttype, sem,
        names_text, st.session_state.key_df, st.session_state.review_df,
        st.session_state.actions_text, reviewed,
    )
    st.session_state.report_status = status_txt
    st.session_state.report_artifacts = artifacts
    st.session_state.report_preview = prev_imgs

if st.session_state.report_status:
    if st.session_state.report_status.startswith("✓"):
        st.success(st.session_state.report_status)
    else:
        st.markdown(st.session_state.report_status)

if st.session_state.report_artifacts:
    st.caption("تحميل: PDF وWord وصورة")
    d1, d2, d3 = st.columns(3)
    with d1:
        fname, data_bytes, _ = st.session_state.report_artifacts["pdf"]
        st.download_button("تحميل PDF", data=data_bytes, file_name=fname, mime="application/pdf")
    with d2:
        fname, data_bytes, _ = st.session_state.report_artifacts["docx"]
        st.download_button(
            "تحميل Word",
            data=data_bytes,
            file_name=fname,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    with d3:
        fname, data_bytes, _ = st.session_state.report_artifacts["png"]
        st.download_button("تحميل صورة PNG", data=data_bytes, file_name=fname, mime="image/png")

if st.session_state.report_preview:
    st.caption("معاينة التقرير")
    p_cols = st.columns(2)
    for idx, p_img in enumerate(st.session_state.report_preview):
        with p_cols[idx % 2]:
            st.image(p_img, caption=f"صفحة {idx + 1}", use_container_width=True)

st.markdown(
    "<div class='foot'>جميع الحقوق محفوظة ©️ مدارس سهما الأهلية – الإشراف الأكاديمي والجودة ١٤٤٨هـ<br>"
    "يُستخدم هذا التطبيق لأغراض تعليمية داخل المدرسة، وتُعالَج الصور لإصدار التقرير فقط ولا يحفظها التطبيق.</div>",
    unsafe_allow_html=True,
)
