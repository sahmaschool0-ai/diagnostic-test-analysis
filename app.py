"""محلل الاختبار – مدارس سهما (Streamlit)"""
import hashlib
import inspect
from typing import List

import pandas as pd
import streamlit as st

import names as N
import vision
import xlsx_io as XI
import pipeline as P
import keyparse
import report as R

st.set_page_config(page_title="محلل الاختبار – مدارس سهما", page_icon="📊", layout="wide")
st.markdown(
    """
<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"], .main { direction: rtl; text-align: right; }
[data-testid="stAppViewContainer"] *:not([data-testid="stIconMaterial"]):not(.material-icons):not(.material-symbols-rounded) {
    font-family: 'Times New Roman', 'Amiri', serif;
}
.block-container { max-width: 1100px; padding-top: 2rem; margin: 0 auto; }
h1, h2, h3, h4, h5, p, label, li, .stMarkdown, [data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"],
[data-testid="stMarkdownContainer"], [data-testid="stAlert"], [data-testid="stFileUploader"] label { text-align: right !important; direction: rtl; }
h1 { color: #14221c; font-weight: 800; border-bottom: 3px solid #255c43; padding-bottom: .4rem; margin-bottom: .4rem; }
h3 { color: #255c43; border-right: 5px solid #255c43; padding-right: .6rem !important; margin-top: 1.6rem; }
[data-testid="stCaptionContainer"] { color: #5d6b66; }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { direction: ltr; border: 1px solid #d4dcd8; border-radius: 8px; }
[data-baseweb="select"] > div, [data-baseweb="input"] > div, textarea { border-radius: 8px !important; }
[data-testid="stSelectbox"] [data-baseweb="select"] div { text-align: right; }
[data-testid="stFileUploaderDropzone"] { border: 1.5px dashed #255c43; background: #f6faf8; border-radius: 10px; }
.stButton > button, .stDownloadButton > button { border-radius: 8px; font-weight: 700; }
.stButton > button[kind="primary"] { background: #255c43; border-color: #255c43; color: #fff; }
.stButton > button[kind="primary"]:hover { background: #1c4733; border-color: #1c4733; }
[data-testid="stMetric"] { background: #f6faf8; border: 1px solid #d4dcd8; border-radius: 10px; padding: 10px 14px; text-align: right; }
[data-testid="stMetricLabel"], [data-testid="stMetricValue"] { justify-content: flex-start; }
[data-testid="stExpander"] { border-radius: 10px; border: 1px solid #d4dcd8; }
.rule-box {
    border-right: 4px solid #255c43; background: #eef6f1; padding: 10px 14px;
    border-radius: 8px; color: #162620; margin-bottom: 12px; line-height: 1.9; text-align: right;
}
.foot { text-align: center !important; color: #5d6b66; font-size: 14px; line-height: 1.8; margin-top: 30px; }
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
KCOLS = P.KCOLS
ORIENT = ["A في أقصى اليمين (ورقة عربية)", "A في أقصى اليسار"]
ss = st.session_state


def wide(fn) -> dict:
    """يمرر عرض الحاوية بما يناسب إصدار Streamlit المثبت (use_container_width أو width='stretch')."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    if "use_container_width" in params:
        return {"use_container_width": True}
    if "width" in params:
        return {"width": "stretch"}
    return {}


def fingerprint(up) -> str:
    """بصمة بمحتوى الملف (وليس الاسم والحجم فقط)."""
    h = hashlib.md5()
    h.update(up.name.encode())
    h.update(bytes(up.getbuffer()))
    return h.hexdigest()


@st.cache_data(show_spinner=False)
def similar_pairs(names_tuple):
    return N.find_similar_pairs(list(names_tuple))


st.title("محلل الاختبار – مدارس سهما")
st.caption("ارفع كشف الأسماء ونموذج الإجابة وأوراق الاختبار، وسيتم ربط الأسماء وقراءة التظليل وتصحيحه ثم مراجعته قبل إصدار التقرير.")
st.markdown(
    "<div class='rule-box'>"
    "• الطالبة التي <b>لا توجد لها ورقة مربوطة باسمها</b> في الكشف تُعدّ <b>غائبة</b>.<br>"
    "• الأوراق التي لم يُطابَق اسمها بوضوح تبقى <b>«غير مربوطة»</b> حتى تختار المعلمة الاسم من القائمة (لا يوجد ربط بالتخمين).<br>"
    "• التظليل المتعدد أو الفارغ يُحتسب خطأً، ويُنبَّه إليه في عمود الملاحظات."
    "</div>",
    unsafe_allow_html=True,
)

# ------------------------------------------------------------------ ١. بيانات الاختبار
st.subheader("١. بيانات الاختبار")
c = st.columns(4)
gender = c[0].radio("القسم", ["بنات", "بنين"], horizontal=True)
stage = c[1].selectbox("المرحلة", list(GRADES))
grade = c[2].selectbox("الصف", GRADES[stage])
sem = c[3].selectbox("الفصل الدراسي", SEMS)
c = st.columns(4)
subject = c[0].selectbox("المادة", SUBJECTS)
subj_other = c[1].text_input("اسم المادة", disabled=subject != "أخرى")
ttype = c[2].selectbox("نوع الاختبار", TTYPES)
year = c[3].text_input("العام الدراسي (هجري)", value="١٤٤٨هـ")

# ------------------------------------------------------------------ ٢. كشف الأسماء
st.subheader("٢. كشف الأسماء")
up_names = st.file_uploader(
    "ملف كشف الأسماء (Excel أو CSV أو Word أو PDF أو صورة)",
    type=["xlsx", "xls", "csv", "docx", "pdf", "png", "jpg", "jpeg", "txt"],
    key="names_up",
)
if up_names and ss.get("names_fp") != fingerprint(up_names):
    got: List[str] = []
    err = None
    tmp: List[str] = []
    with st.spinner("قراءة كشف الأسماء…"):
        try:
            got = N.parse_names_file(P.save_upload(up_names, tmp))
        except Exception as ex:  # noqa: BLE001
            err = ex
        finally:
            P.cleanup(tmp)
    ss.names_fp = fingerprint(up_names)
    ss.names_df = pd.DataFrame({"الاسم": got}, dtype="str")
    ss.names_ver = ss.get("names_ver", 0) + 1
    if err:
        st.error(f"تعذرت قراءة الملف: {err}")
    elif got:
        st.success(f"عدد الأسماء المقروءة: {R.ar(len(got))}. راجعي القائمة وصحّحي أي اسم عند الحاجة.")
        if up_names.name.lower().endswith((".png", ".jpg", ".jpeg")) and not P.claude_available():
            st.warning(
                "قراءة الأسماء من الصور بدون الذكاء الاصطناعي ضعيفة وقد تحوي أخطاء أو تكرارًا. "
                "الأدق: رفع Excel أو Word أو لصق الأسماء في الصندوق التالي، أو تفعيل مفتاح Gemini (مجاني) أو Claude."
            )
    else:
        st.warning("لم تُقرأ أسماء من الملف؛ يمكنك إضافتها يدويًا في الجدول.")

if "names_df" not in ss or not isinstance(ss.names_df, pd.DataFrame):
    ss.names_df = pd.DataFrame({"الاسم": pd.Series([], dtype="str")})
else:
    ss.names_df = ss.names_df.astype({"الاسم": "str"})

with st.expander("أو الصقي الأسماء هنا (سطر لكل اسم، أو افصلي بين الأسماء بعلامة /)"):
    pasted = st.text_area("الأسماء", height=160, key="paste_names", label_visibility="collapsed")
    if st.button("اعتماد الأسماء الملصوقة") and pasted.strip():
        ss.names_df = pd.DataFrame({"الاسم": N.from_text(pasted)}, dtype="str")
        ss.names_ver = ss.get("names_ver", 0) + 1
        st.rerun()

names_ed = st.data_editor(
    ss.names_df,
    num_rows="dynamic",
    hide_index=True,
    key=f"names_ed_{ss.get('names_ver', 0)}",
    column_config={"الاسم": st.column_config.TextColumn("الاسم", required=False)},
    **wide(st.data_editor),
)
raw_names = [str(x).strip() for x in names_ed["الاسم"].tolist() if str(x).strip() and str(x) not in ("None", "nan")]
names, dup_names = P.uniquify(raw_names)
if dup_names:
    st.warning(
        "توجد أسماء مكررة في الكشف وأُضيف لها رقم تمييز: " + "، ".join(dup_names)
        + ". إن كان التكرار خطأً فاحذفي الصف الزائد."
    )
pairs = similar_pairs(tuple(names)) if 0 < len(names) <= 400 else []
if pairs:
    with st.expander(f"أسماء متشابهة ({R.ar(len(pairs))}) – للتأكد أنها لطالبات مختلفات"):
        for a, b in pairs:
            st.write(f"• {a}  ⟷  {b}")

# ------------------------------------------------------------------ ٣. نموذج الإجابة
st.subheader("٣. نموذج الإجابة")
up_key = st.file_uploader(
    "ملف نموذج الإجابة (Word أو PDF أو صورة): يُقرأ منه رقم السؤال والإجابة والدرجة والمهارة",
    type=["docx", "pdf", "png", "jpg", "jpeg"],
    key="key_up",
)
if up_key and ss.get("key_fp") != fingerprint(up_key):
    parsed_key, err = [], None
    tmp = []
    with st.spinner("قراءة نموذج الإجابة…"):
        try:
            parsed_key = keyparse.parse_any(P.save_upload(up_key, tmp))
        except Exception as ex:  # noqa: BLE001
            err = ex
        finally:
            P.cleanup(tmp)
    ss.key_fp = fingerprint(up_key)
    ss.key_ver = ss.get("key_ver", 0) + 1
    if err:
        st.error(f"تعذرت قراءة الملف: {err}")
    if parsed_key:
        ss.key_df = pd.DataFrame(
            [[k["q"], k["answer"], k["marks"], k["skill"]] for k in parsed_key], columns=KCOLS
        )
        st.success(f"عدد الأسئلة المقروءة: {R.ar(len(parsed_key))}. راجعي الجدول فالقراءة الضوئية قد تخطئ.")
    elif not err:
        st.warning("لم يُعثر على جدول كامل في الملف؛ يمكنك إدخال أو تعديل نموذج الإجابة في الجدول.")

if "key_df" not in ss:
    ss.key_df = pd.DataFrame([[str(i), "", 1, ""] for i in range(1, 11)], columns=KCOLS)

st.caption("الإجابة حرف A أو B أو C أو D (أو أ ب ج د)، أو كلمة «مقالي». الدرجة تقبل الكسور مثل 0.5. المهارة بالعربية أو الإنجليزية.")
key_ed = st.data_editor(
    ss.key_df,
    num_rows="dynamic",
    hide_index=True,
    key=f"key_ed_{ss.get('key_ver', 0)}",
    column_config={"المهارة": st.column_config.TextColumn("المهارة", required=False)},
    **wide(st.data_editor),
)
key = P.key_list(key_ed)
problems = P.key_problems(key)
_path_b = str(ss.get("path_choice", "")).startswith("ملف")
for pr in problems:
    if _path_b and pr.startswith("أسئلة بلا إجابة"):
        continue  # في مسار Excel تُدخل الدرجة رقمًا إن لم توجد إجابة صحيحة
    st.error(pr)

# ------------------------------------------------------------------ ٤. أوراق الاختبار
st.subheader("٤. إدخال النتائج")
path = st.radio(
    "طريقة إدخال نتائج الطالبات",
    ["قراءة أوراق الاختبار (PDF أو صور)", "ملف Excel (تنزيل نموذج جاهز ثم رفعه معبّأً)"],
    horizontal=True, key="path_choice",
)
if path.startswith("قراءة"):
    c = st.columns([3, 1, 2])
    papers_up = c[0].file_uploader(
        "ملف PDF لأوراق الاختبار (أو صور)", type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=True, key="papers_up",
    )
    use_ai = False
    if P.claude_available():
        use_ai = st.checkbox(f"قراءة الأسماء المكتوبة بخط اليد بالذكاء الاصطناعي ({vision.provider_label()}) ومطابقتها بالكشف", value=True)
    ppp = c[1].number_input("عدد صفحات الورقة الواحدة", min_value=1, max_value=6, value=1)
    orient = c[2].selectbox("ترتيب الخيارات في ورقة الإجابة", ORIENT)
    rtl = orient == ORIENT[0]

    can_read = bool(papers_up) and bool(names) and bool(key) and not problems
    if papers_up and not names:
        st.info("أضيفي كشف الأسماء أولًا.")
    if st.button("قراءة الأوراق وتصحيحها", type="primary", disabled=not can_read):
        tmp = []
        try:
            with st.spinner("تجهيز صفحات الاختبار…"):
                pages: List[str] = []
                for u in papers_up:
                    p = P.save_upload(u, tmp)
                    pages += P.pdf_pages(p, tmp) if p.lower().endswith(".pdf") else [p]
            sheets = pages[:: int(ppp)]
            ss.read_notes = []
            use_key = key
            bar = st.progress(0.0, text="قراءة الأوراق…")

            def on_progress(i: int, n: int) -> None:
                bar.progress(min(i / max(n, 1), 1.0), text=f"معالجة الورقة {min(i + 1, n)} من {n}")

            results: list = []
            df, strips = P.read_papers(
                sheets, use_key, names, rtl=rtl, on_progress=on_progress,
                use_claude_names=use_ai, results_out=results,
            )
            ss.read_notes = ss.get("read_notes", []) + P.key_conflicts(use_key, results)
            bar.empty()
            ss.review_df, ss.strips = df, strips
            ss.read_notes = ss.get("read_notes", [])
            ss.review_ver = ss.get("review_ver", 0) + 1
            ss.pop("out", None)
        except Exception as ex:  # noqa: BLE001
            st.error(f"تعذرت معالجة الأوراق: {ex}")
        finally:
            P.cleanup(tmp)

else:
    st.caption(
        "نزّلي النموذج (فيه الأسماء والمهارات والدرجات والإجابات الصحيحة وعمود حضور 1/0)، عبّئي إجابات الطالبات "
        "أو درجاتهن، ثم ارفعيه ليخرج التقرير دون قراءة ضوئية."
    )
    if names and key:
        meta0 = dict(ttype=ttype, subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject, grade=grade, stage=stage)
        st.download_button(
            "تنزيل نموذج Excel", XI.build_template(names, key, meta0), "نموذج_إدخال_النتائج.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", **wide(st.download_button),
        )
    else:
        st.info("أضيفي كشف الأسماء ونموذج الإجابة (المهارات والدرجات) أولًا، ثم نزّلي النموذج.")
    up_x = st.file_uploader("ارفعي ملف Excel بعد تعبئته", type=["xlsx"], key="xlsx_up")
    if up_x and ss.get("xlsx_fp") != fingerprint(up_x):
        try:
            res = XI.parse_filled(bytes(up_x.getbuffer()))
        except Exception as ex:  # noqa: BLE001
            res = dict(errors=[f"تعذرت قراءة الملف: {ex}"])
        ss.xlsx_fp = fingerprint(up_x)
        if res["errors"]:
            for er in res["errors"]:
                st.error(er)
        else:
            ss.names_df = pd.DataFrame({"الاسم": res["names"]}, dtype="str")
            ss.names_ver = ss.get("names_ver", 0) + 1
            ss.key_df = pd.DataFrame([[k["q"], k["answer"], k["marks"], k["skill"]] for k in res["key"]], columns=KCOLS)
            ss.key_ver = ss.get("key_ver", 0) + 1
            rows = []
            for i, r in enumerate(res["rows"]):
                rows.append({"الورقة": i + 1, "الاسم": r["name"], **{f"س{q}": v for q, v in r["answers"].items()}, "ملاحظات": "من ملف Excel"})
            ss.review_df, ss.strips = pd.DataFrame(rows), [None] * len(rows)
            ss.read_notes = res["notes"]
            ss.review_ver = ss.get("review_ver", 0) + 1
            ss.pop("out", None)
            st.rerun()

# ------------------------------------------------------------------ ٥. المراجعة
if "review_df" in ss:
    st.subheader("٥. مراجعة النتائج والتصحيح")
    _notes = ss.get("read_notes", [])
    if _notes:
        st.warning("ملاحظات على المدخلات (" + R.ar(len(_notes)) + "):\n\n" + "\n".join(f"- {x}" for x in _notes))
    if any(im is not None for im in ss.strips):
        with st.expander("معاينة خانات الأسماء في الأوراق", expanded=False):
            cols = st.columns(2)
            for i, im in enumerate(ss.strips):
                if im is not None:
                    cols[i % 2].image(im, caption=f"الورقة {R.ar(i + 1)}", **wide(st.image))

    df = ss.review_df.copy()
    pending = [i for i in range(len(df)) if df.at[i, "الاسم"] == P.UNMATCHED]
    if pending:
        with st.expander(f"ربط الأوراق بالأسماء ({R.ar(len(pending))} ورقة) – صورة الاسم بجانب قائمة الأسماء", expanded=True):
            taken = set(df.loc[df["الاسم"] != P.UNMATCHED, "الاسم"])
            for i in pending:
                c1, c2 = st.columns([3, 2])
                if ss.strips[i] is not None:
                    c1.image(ss.strips[i], caption=f"الورقة {R.ar(i + 1)}", **wide(st.image))
                pick = c2.selectbox(
                    f"اسم صاحبة الورقة {R.ar(i + 1)}", [P.UNMATCHED] + [n for n in names if n not in taken],
                    key=f"assign_{ss.get('review_ver', 0)}_{i}", label_visibility="collapsed",
                )
                if pick != P.UNMATCHED:
                    df.at[i, "الاسم"] = pick
    cfg = {
        "الورقة": st.column_config.NumberColumn(disabled=True),
        "الاسم": st.column_config.SelectboxColumn(options=[P.UNMATCHED] + names),
        "ملاحظات": st.column_config.TextColumn(disabled=True),
    }
    for k in key:
        col = f"س{k['q']}"
        if k["essay"]:
            if col not in df.columns:
                df[col] = float("nan")
            df[col] = pd.to_numeric(df[col], errors="coerce")
            cfg[col] = st.column_config.NumberColumn(
                f"{col} (مقالي /{R.num(k['marks'])})", min_value=0.0, max_value=float(k["marks"]), step=0.5
            )
        elif col not in df.columns:
            df[col] = ""
    st.caption("عدّلي أي خانة ظاهرة خطؤها. درجات المقالي تُدخل رقمًا (حتى درجة السؤال).")
    rev = st.data_editor(
        df, hide_index=True, column_config=cfg,
        key=f"rev_{ss.get('review_ver', 0)}_{hash(tuple(df['الاسم']))}", **wide(st.data_editor),
    )

    scores, student_answers, unmatched, dup_sel = P.scores_from_review(rev, key, names)
    if unmatched:
        st.warning(f"{R.ar(unmatched)} ورقة غير مربوطة باسم في الكشف ولن تُحتسب. اختاري الاسم من عمود «الاسم» إن لزم.")
    if dup_sel:
        st.error("اسم مختار لأكثر من ورقة: " + "، ".join(dup_sel) + ". صحّحي الاختيار قبل إصدار التقرير.")

    stt = R.compute(names, key, scores, student_answers)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("إجمالي الكشف", R.ar(len(names)))
    c2.metric("الحاضرات (المصححات)", R.ar(len(stt["T"])))
    c3.metric("الغائبات", R.ar(len(stt["absent_names"])))
    c4.metric("أوراق غير مربوطة", R.ar(unmatched))

    # ------------------------------------------------------------------ ٦. التقرير
    st.subheader("٦. الاعتماد وإصدار التقرير")
    meta = dict(
        gender="F" if gender == "بنات" else "M",
        stage=stage, grade=grade,
        subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject,
        ttype=ttype, sem=sem, year=year.strip() or "١٤٤٨هـ",
    )
    sugg_list = R.suggest_actions(stt, meta["gender"]) if (names and key) else []
    acts = st.text_area(
        "الإجراءات المقترحة (إجراء في كل سطر، ويمكن تعديلها)", value="\n".join(sugg_list), height=150
    )

    ready = bool(names and key and not problems and not dup_sel and stt["T"])
    if not stt["T"]:
        st.info("لا توجد أوراق مربوطة بعد؛ اربطي الأوراق بالأسماء لإصدار التقرير.")
    if st.button("اعتماد وإصدار التقرير", type="primary", disabled=not ready):
        try:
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
        except Exception as ex:  # noqa: BLE001
            st.error(f"تعذر إصدار التقرير: {ex}")

    if "out" in ss:
        o = ss.out
        st.success("تم إصدار التقرير بنجاح.")
        c = st.columns(3)
        c[0].download_button("تحميل PDF", o["pdf"], o["base"] + ".pdf", "application/pdf", **wide(c[0].download_button))
        c[1].download_button(
            "تحميل Word", o["docx"], o["base"] + ".docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            **wide(c[1].download_button),
        )
        c[2].download_button("تحميل صورة", o["png"], o["base"] + ".png", "image/png", **wide(c[2].download_button))
        c = st.columns(2)
        for i, im in enumerate(o["prev"]):
            c[i % 2].image(im, caption=f"الصفحة {R.ar(i + 1)}", **wide(st.image))

st.markdown(
    f"<div class='foot'>جميع الحقوق محفوظة © مدارس سهما الأهلية – الإشراف الأكاديمي والجودة {year}<br>"
    "يُستخدم هذا التطبيق لأغراض تعليمية داخل المدرسة، وتُعالَج الملفات مؤقتًا لإصدار التقرير وتُحذف الملفات المؤقتة فور انتهاء المعالجة.</div>",
    unsafe_allow_html=True,
)
