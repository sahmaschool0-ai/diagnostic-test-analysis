
"""محلل الاختبار – مدارس سهما (Streamlit)
يرفع المعلم: كشف الأسماء، ونموذج الإجابة بمهاراته، وملف PDF لأوراق الطلاب.
يقرأ البرنامج التظليل ونموذج الإجابة مجانًا دون ذكاء اصطناعي، ثم تُراجع النتائج قبل الاعتماد،
ويصدر تقرير التحليل PDF وWord وصورة.
"""
import hashlib
import os
import re
import tempfile

import pandas as pd
import streamlit as st

import keyparse
import names as N
import omr
import report as R

st.set_page_config(page_title="محلل الاختبار – مدارس سهما", page_icon="📊", layout="wide")
st.markdown("""
<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] { direction: rtl; }
[data-testid="stAppViewContainer"] *:not([data-testid="stIconMaterial"]):not(.material-icons):not(.material-symbols-rounded) { font-family: 'Times New Roman', 'Amiri', serif; }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { direction: ltr; }
.note { border-right: 4px solid #b3261e; background: #fbe9e7; padding: 10px 14px; border-radius: 6px; color: #1c2a26; }
.foot { text-align: center; color: #5d6b66; font-size: 14px; line-height: 1.8; margin-top: 30px; }
</style>
""", unsafe_allow_html=True)

GRADES = {"ابتدائي": ["أول", "ثاني", "ثالث", "رابع", "خامس", "سادس"],
          "متوسط": ["أول", "ثاني", "ثالث"], "ثانوي": ["أول", "ثاني", "ثالث"]}
SUBJECTS = ["لغتي", "رياضيات", "علوم", "اللغة الإنجليزية", "فيزياء", "كيمياء", "أحياء", "أخرى"]
TTYPES = ["الاختبار التقويمي ١", "الاختبار التقويمي ٢", "الاختبار التقويمي ٣", "الاختبار التشخيصي", "اختبار نافس"]
SEMS = ["الفصل الدراسي الأول", "الفصل الدراسي الثاني"]
LETTER = {"A": "A", "B": "B", "C": "C", "D": "D", "أ": "A", "ا": "A", "ب": "B", "ج": "C", "د": "D"}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
KCOLS = ["رقم السؤال", "الإجابة", "الدرجة", "المهارة"]
NONE = "— اختر الاسم —"
ss = st.session_state


# ---------- أدوات ----------
def letters(v):
    s = str(v or "").strip().upper()
    return "".join(sorted({LETTER[c] for c in s if c in LETTER}))


def to_num(v, default=None):
    try:
        return float(str(v).translate(DIGITS).strip())
    except (TypeError, ValueError):
        return default


def save_upload(up):
    d = tempfile.mkdtemp()
    p = os.path.join(d, re.sub(r"[^\w.\-]", "_", up.name) or "file")
    with open(p, "wb") as f:
        f.write(up.getbuffer())
    return p


def fingerprint(ups):
    ups = ups if isinstance(ups, list) else [ups]
    h = hashlib.md5()
    for u in ups:
        h.update(u.name.encode())
        h.update(str(u.size).encode())
    return h.hexdigest()


def pdf_pages(path):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    d = tempfile.mkdtemp()
    out = []
    for i in range(len(pdf)):
        p = os.path.join(d, f"page{i + 1}.png")
        pdf[i].render(scale=200 / 72).to_pil().save(p)
        out.append(p)
    return out


def key_list(df):
    key = []
    for _, r in df.iterrows():
        q = str(r.get("رقم السؤال", "") or "").translate(DIGITS).strip()
        if not q or q.lower() in ("nan", "none"):
            continue
        raw = str(r.get("الإجابة", "") or "")
        essay = "مقال" in raw
        skill = str(r.get("المهارة", "") or "").strip()
        key.append(dict(q=q, answer="" if essay else letters(raw)[:1], essay=essay,
                        marks=to_num(r.get("الدرجة"), 1) or 1,
                        skill="" if skill.lower() in ("nan", "none") else skill))
    return key


def ar_list(xs):
    return "، ".join(R.ar(x) for x in xs)


# ---------- الواجهة ----------
st.title("محلل الاختبار – مدارس سهما")
st.caption("ارفع كشف الأسماء ونموذج الإجابة وملف PDF لأوراق الاختبار، وراجع النتائج قبل الاعتماد، ثم حمّل تقرير التحليل.")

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

# ---------- كشف الأسماء ----------
st.subheader("٢. كشف الأسماء")
up = st.file_uploader("ملف كشف الأسماء (Excel أو Word أو PDF أو صورة)",
                      type=["xlsx", "xls", "csv", "docx", "pdf", "png", "jpg", "jpeg", "txt"], key="names_up")
if up and ss.get("names_fp") != fingerprint(up):
    with st.spinner("قراءة كشف الأسماء…"):
        try:
            got = N.parse_names_file(save_upload(up))
        except Exception:
            got = []
    ss.names_fp = fingerprint(up)
    ss.names_df = pd.DataFrame({"الاسم": got})
    ss.names_ver = ss.get("names_ver", 0) + 1
    if got:
        st.success(f"عدد الأسماء المقروءة: {R.ar(len(got))}. راجعها مع الكشف الورقي.")
    else:
        st.error("لم تُقرأ أسماء من الملف. اكتبها في الجدول، أو ارفع الكشف بصيغة Excel أو Word.")
if "names_df" not in ss:
    ss.names_df = pd.DataFrame({"الاسم": pd.Series([], dtype=str)})
st.caption("يمكن تعديل أي اسم أو إضافته أو حذفه. إن كان اسم غير واضح فاكتب بجانبه ؟ حتى يُوضَّح، ولن يصدر التقرير قبل توضيحه.")
names_ed = st.data_editor(ss.names_df, num_rows="dynamic", width="stretch",
                          key=f"names_ed_{ss.get('names_ver', 0)}",
                          column_config={"الاسم": st.column_config.TextColumn("الاسم", width="large")})
names = [str(x).strip() for x in names_ed["الاسم"].tolist() if str(x).strip() and str(x) != "None"]

# ---------- نموذج الإجابة ----------
st.subheader("٣. نموذج الإجابة")
up = st.file_uploader("ملف نموذج الإجابة (Word أو PDF أو صورة): يُقرأ منه رقم السؤال والإجابة والمهارة",
                      type=["docx", "pdf", "png", "jpg", "jpeg"], key="key_up")
if up and ss.get("key_fp") != fingerprint(up):
    with st.spinner("قراءة نموذج الإجابة…"):
        try:
            key = keyparse.parse_any(save_upload(up))
        except Exception:
            key = []
    ss.key_fp = fingerprint(up)
    ss.key_ver = ss.get("key_ver", 0) + 1
    if key:
        ss.key_df = pd.DataFrame([[k["q"], k["answer"], k["marks"], k["skill"]] for k in key], columns=KCOLS)
        miss = [k["q"] for k in key if not k["answer"]]
        st.success(f"عدد الأسئلة المقروءة: {R.ar(len(key))}. راجع الإجابات والمهارات في الجدول."
                   + (" لم تُقرأ إجابة السؤال: " + ar_list(miss) + "." if miss else ""))
    else:
        st.error("لم يُعثر على جدول نموذج الإجابة في الملف. اكتب النموذج في الجدول.")
with st.expander("أو اقرأ الإجابات الصحيحة من ورقة تظليل مظللة بالإجابات"):
    up2 = st.file_uploader("ورقة التظليل النموذجية (PDF أو صورة)", type=["pdf", "png", "jpg", "jpeg"], key="keysheet_up")
    if up2 and ss.get("keysheet_fp") != fingerprint(up2):
        ss.keysheet_fp = fingerprint(up2)
        p = save_upload(up2)
        p = pdf_pages(p)[0] if p.lower().endswith(".pdf") else p
        res = omr.read_sheet(omr.load_image(p))
        if res["ok"]:
            ans = res["answers"]
            last = max((i for i, a in enumerate(ans) if a["choice"]), default=-1)
            base = ss.get("key_df")
            rows = base.values.tolist() if base is not None and len(base) else []
            while len(rows) < last + 1:
                rows.append([str(len(rows) + 1), "", 1, ""])
            for j in range(last + 1):
                rows[j][1] = ans[j]["choice"] if ans[j]["state"] == "ok" else ""
            ss.key_df = pd.DataFrame(rows, columns=KCOLS)
            ss.key_ver = ss.get("key_ver", 0) + 1
            st.success(f"عدد الإجابات المقروءة: {R.ar(last + 1)}. اكتب المهارة لكل سؤال.")
        else:
            st.error(res["error"])
if "key_df" not in ss:
    ss.key_df = pd.DataFrame([[str(i), "", 1, ""] for i in range(1, 11)], columns=KCOLS)
st.caption("الإجابة حرف A أو B أو C أو D، أو كلمة «مقالي» للسؤال المقالي. المهارة مهارة حقيقية لا اسم درس.")
key_ed = st.data_editor(ss.key_df, num_rows="dynamic", width="stretch", key=f"key_ed_{ss.get('key_ver', 0)}",
                        column_config={"المهارة": st.column_config.TextColumn(width="large")})
key = key_list(key_ed)

# ---------- أوراق الطلاب ----------
st.subheader("٤. أوراق الاختبار المصححة")
c = st.columns([3, 1])
papers_up = c[0].file_uploader("ملف PDF واحد فيه كل الأوراق بنفس ترتيب كشف الأسماء (أو صور)",
                               type=["pdf", "png", "jpg", "jpeg"], accept_multiple_files=True, key="papers_up")
ppp = c[1].number_input("عدد صفحات الورقة الواحدة", min_value=1, max_value=6, value=1)

if st.button("قراءة الأوراق", type="primary", disabled=not papers_up):
    if not key:
        st.error("أكمل نموذج الإجابة أولًا.")
    else:
        pages = []
        with st.spinner("تجهيز الملف…"):
            for u in papers_up:
                p = save_upload(u)
                pages += pdf_pages(p) if p.lower().endswith(".pdf") else [p]
        sheets = pages[::int(ppp)]
        mcq = [k for k in key if not k["essay"]]
        bar = st.progress(0.0, text="قراءة الأوراق…")
        rows, strips = [], []
        for i, path in enumerate(sheets):
            bar.progress((i + 1) / len(sheets), text=f"قراءة الورقة {i + 1} من {len(sheets)}")
            cells = {k["q"]: "" for k in key}
            notes = []
            try:
                res = omr.read_sheet(omr.load_image(path))
            except Exception:
                res = {"ok": False, "error": "تعذّر فتح الصفحة."}
            if res["ok"]:
                ans = res["answers"]
                blank, multi, unsure = [], [], []
                for j, k in enumerate(mcq):
                    if j < len(ans):
                        cells[k["q"]] = ans[j]["choice"]
                        {"blank": blank, "multi": multi, "unsure": unsure}.get(ans[j]["state"], []).append(k["q"])
                if blank:
                    notes.append("بلا تظليل: " + ar_list(blank))
                if multi:
                    notes.append("تظليل مزدوج: " + ar_list(multi))
                if unsure:
                    notes.append("تظليل غير واضح: " + ar_list(unsure))
                strips.append(res["name_strip"])
            else:
                notes.append(res["error"] + " أدخل الإجابات يدويًا.")
                from PIL import Image
                im = Image.open(path).convert("RGB")
                strips.append(im.crop((0, 0, im.width, int(im.height * 0.3))))
            rows.append({"الورقة": i + 1, "الاسم": names[i] if i < len(names) else NONE,
                         **{f"س{k['q']}": cells[k["q"]] for k in key}, "ملاحظات": "؛ ".join(notes)})
        bar.empty()
        ss.review_df = pd.DataFrame(rows)
        ss.strips = strips
        ss.review_ver = ss.get("review_ver", 0) + 1
        ss.pop("out", None)
        msg = f"عدد الأوراق المقروءة: {R.ar(len(sheets))}."
        if len(sheets) != len(names):
            msg += f" عدد الأوراق لا يساوي عدد الأسماء ({R.ar(len(names))})، ومن لا ورقة له يُعدّ غائبًا."
        st.success(msg)

# ---------- المراجعة ----------
if "review_df" in ss:
    st.subheader("٥. المراجعة قبل الاعتماد")
    st.markdown("<div class='note'><b>ملاحظة مهمة قبل التحميل:</b> تُراجَع الأسماء والدرجات المقروءة مع كشف الدرجات الورقي سطرًا سطرًا. "
                "وأي اسم غير واضح الخط يُوضَّح أولًا، ولا يصدر التقرير قبل توضيحه.</div>", unsafe_allow_html=True)
    st.write("")
    with st.expander("خانة الاسم في كل ورقة (للمقارنة بالاسم في الجدول)", expanded=True):
        cols = st.columns(2)
        for i, im in enumerate(ss.strips):
            cols[i % 2].image(im, caption=f"الورقة {R.ar(i + 1)}", width="stretch")
    df = ss.review_df.copy()
    for k in key:
        if f"س{k['q']}" not in df.columns:
            df[f"س{k['q']}"] = ""
    cfg = {"الورقة": st.column_config.NumberColumn(disabled=True, width="small"),
           "الاسم": st.column_config.SelectboxColumn(options=[NONE] + names, width="large"),
           "ملاحظات": st.column_config.TextColumn(disabled=True, width="large")}
    st.caption("اختر الاسم الصحيح لكل ورقة، وعدّل أي إجابة. أسئلة الاختيار بحرف (A B C D)، والمقالي بالدرجة.")
    rev = st.data_editor(df, width="stretch", hide_index=True, column_config=cfg,
                         key=f"rev_{ss.get('review_ver', 0)}")

    # التحقق
    issues, scores, used = [], {}, {}
    unclear = [n for n in names if "?" in n or "؟" in n]
    if not names:
        issues.append("لا توجد أسماء في الكشف.")
    if unclear:
        issues.append("أسماء غير واضحة تحتاج توضيحًا: " + "، ".join(unclear))
    if len(set(names)) != len(names):
        issues.append("يوجد اسم مكرر في الكشف.")
    if any(not k["skill"] for k in key):
        issues.append("أسئلة بلا مهارة في نموذج الإجابة.")
    nokey = [k["q"] for k in key if not k["essay"] and not k["answer"]]
    if nokey:
        issues.append("أدخل الإجابة الصحيحة في نموذج الإجابة للسؤال: " + ar_list(nokey))
    for _, r in rev.iterrows():
        paper = R.ar(int(r["الورقة"]))
        nm = r["الاسم"]
        if not nm or nm == NONE or nm not in names:
            issues.append(f"الورقة {paper}: اختر اسم صاحبها.")
            continue
        if nm in used:
            issues.append(f"الورقتان {used[nm]} و{paper} مربوطتان بالاسم نفسه: {nm}.")
            continue
        used[nm] = paper
        sc, empty = {}, 0
        for k in key:
            v = r.get(f"س{k['q']}", "")
            v = "" if v is None or str(v).lower() in ("nan", "none") else v
            if k["essay"]:
                x = to_num(v)
                if x is None:
                    issues.append(f"الورقة {paper}: أدخل درجة السؤال المقالي {R.ar(k['q'])}.")
                    x = 0
                sc[k["q"]] = min(max(x, 0), k["marks"])
            else:
                # تظليل مزدوج دون شطب: يُحتسب صحيحًا إن كان أحدهما الصحيح
                sc[k["q"]] = k["marks"] if k["answer"] and k["answer"] in letters(v) else 0
                empty += letters(v) == ""
        n_mcq = sum(1 for k in key if not k["essay"])
        if n_mcq and empty == n_mcq:
            issues.append(f"الورقة {paper}: لا توجد إجابات مقروءة؛ أدخلها يدويًا.")
        scores[nm] = sc
    warn = [f"الورقة {R.ar(int(r['الورقة']))}: {r['ملاحظات']}" for _, r in rev.iterrows() if str(r.get("ملاحظات") or "").strip()]
    if warn:
        with st.expander(f"تنبيهات القراءة ({R.ar(len(warn))}) – راجعها مع الأوراق"):
            for x in warn:
                st.write("- " + x)

    # ---------- الاعتماد والتقرير ----------
    st.subheader("٦. الاعتماد وإصدار التقرير")
    meta = dict(gender="F" if gender == "بنات" else "M", stage=stage, grade=grade,
                subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject, ttype=ttype, sem=sem)
    st_ok = bool(scores) and bool(key)
    sugg = "\n".join(R.suggest_actions(R.compute(names, key, scores), meta["gender"])) if st_ok else ""
    acts = st.text_area("الإجراءات المقترحة (إجراء في كل سطر، ويمكن تعديلها)", value=sugg, height=160,
                        key=f"acts_{hashlib.md5(sugg.encode()).hexdigest()}")
    if issues:
        st.markdown("**لا يصدر التقرير قبل معالجة ما يلي:**")
        for x in issues:
            st.markdown(f"- :red[{x}]")
    reviewed = st.checkbox("راجعتُ الأسماء والدرجات مع كشف الدرجات، وكل الأسماء واضحة.")
    if st.button("اعتماد وإصدار التقرير", type="primary", disabled=bool(issues) or not reviewed):
        with st.spinner("إصدار التقرير…"):
            stt = R.compute(names, key, scores)
            al = [a.strip() for a in acts.splitlines() if a.strip()] or R.suggest_actions(stt, meta["gender"])
            pdf = R.build_pdf(meta, stt, al)
            pages = R.pdf_to_pngs(pdf, 2.0)
            ss.out = dict(pdf=pdf, docx=R.build_docx(pages), png=R.build_png(pages),
                          prev=[p.resize((p.width // 2, p.height // 2)) for p in pages],
                          base=f"تحليل_{meta['ttype']}_{meta['subject']}_{grade}_{stage}".replace(" ", "_"))
    if "out" in ss:
        o = ss.out
        st.success("صدر التقرير.")
        c = st.columns(3)
        c[0].download_button("تحميل PDF", o["pdf"], o["base"] + ".pdf", "application/pdf", width="stretch")
        c[1].download_button("تحميل Word", o["docx"], o["base"] + ".docx",
                             "application/vnd.openxmlformats-officedocument.wordprocessingml.document", width="stretch")
        c[2].download_button("تحميل صورة", o["png"], o["base"] + ".png", "image/png", width="stretch")
        c = st.columns(2)
        for i, im in enumerate(o["prev"]):
            c[i % 2].image(im, caption=f"الصفحة {R.ar(i + 1)}", width="stretch")

st.markdown("<div class='foot'>جميع الحقوق محفوظة © مدارس سهما الأهلية – الإشراف الأكاديمي والجودة ١٤٤٨هـ<br>"
            "يُستخدم هذا التطبيق لأغراض تعليمية داخل المدرسة، وتُعالَج الصور لإصدار التقرير فقط ولا يحفظها التطبيق.</div>",
            unsafe_allow_html=True)
