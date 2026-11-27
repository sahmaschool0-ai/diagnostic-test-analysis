"""محلل الاختبار – مدارس سهما
يقرأ جدول «نموذج التظليل» من صور أوراق الاختبار، ثم يحلل النتائج حسب المهارة والسؤال
ويصدر التقرير PDF وWord وصورة. مجاني بالكامل ولا يستخدم أي خدمة مدفوعة.
"""
import os
import re
import tempfile

import gradio as gr
import pandas as pd

import keyparse
import omr
import report as R

GRADES = {"ابتدائي": ["أول", "ثاني", "ثالث", "رابع", "خامس", "سادس"],
          "متوسط": ["أول", "ثاني", "ثالث"], "ثانوي": ["أول", "ثاني", "ثالث"]}
SUBJECTS = ["لغتي", "رياضيات", "علوم", "اللغة الإنجليزية", "فيزياء", "كيمياء", "أحياء", "أخرى"]
TTYPES = ["الاختبار التقويمي ١", "الاختبار التقويمي ٢", "الاختبار التقويمي ٣", "الاختبار التشخيصي", "اختبار نافس"]
SEMS = ["الفصل الدراسي الأول", "الفصل الدراسي الثاني"]
LETTER = {"A": "A", "B": "B", "C": "C", "D": "D", "أ": "A", "ا": "A", "ب": "B", "ج": "C", "د": "D"}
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
        key.append(dict(q=q, answer="" if essay else letters(raw)[:1], essay=essay, marks=marks,
                        skill="" if skill.lower() == "nan" else skill))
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


def to_pages(files):
    paths = []
    for f in files or []:
        path = f if isinstance(f, str) else f.name
        paths.extend(pdf_pages(path) if path.lower().endswith(".pdf") else [path])
    return paths


def ar_list(xs):
    return "، ".join(R.ar(x) for x in xs)


def read_key_file(file):
    """قراءة نموذج الإجابة الموحد (Word أو PDF أو صورة): رقم السؤال والإجابة والمهارة."""
    if not file:
        return gr.update(), "ارفع ملف نموذج الإجابة أولًا."
    path = file if isinstance(file, str) else file.name
    try:
        key = keyparse.parse_any(path)
    except Exception:
        key = []
    if not key:
        return gr.update(), "لم يُعثر على جدول نموذج الإجابة في الملف. تأكد أن الجدول ظاهر كاملًا، أو اكتب النموذج في الجدول."
    rows = [[k["q"], k["answer"], k["marks"], k["skill"]] for k in key]
    miss = [k["q"] for k in key if not k["answer"]]
    msg = f"عدد الأسئلة المقروءة من نموذج الإجابة: {R.ar(len(key))}. راجع الإجابات والمهارات في الجدول قبل المتابعة."
    if miss:
        msg += " لم تُقرأ إجابة السؤال: " + ar_list(miss) + "، فاكتبها في الجدول."
    if not path.lower().endswith(".docx"):
        msg += " القراءة من الصور قد تخطئ في حرف أو كلمة، فراجع المهارات بدقة."
    return pd.DataFrame(rows, columns=KEY_COLS), msg


def read_key_image(file, key_df):
    """قراءة الإجابات الصحيحة من ورقة إجابة مظللة بالإجابات الصحيحة (ورقة المعلم)."""
    if not file:
        return gr.update(), "ارفع صورة ورقة الإجابة النموذجية أولًا."
    path = to_pages([file])[0]
    try:
        res = omr.read_sheet(omr.load_image(path))
    except Exception:
        res = {"ok": False, "error": "تعذّر فتح الصورة."}
    if not res["ok"]:
        return gr.update(), res["error"] + " أعد التصوير، أو اكتب الإجابات في الجدول."
    df = pd.DataFrame(key_df) if key_df is not None else default_key(0)
    df = df.reindex(columns=KEY_COLS)
    ans = res["answers"]
    # آخر صف مظلل يحدد عدد أسئلة الاختيار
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
def read_papers(files, ppp, names_text, key_df, progress=gr.Progress()):
    names = parse_names(names_text)
    key = parse_key(key_df)
    if not files:
        return gr.update(), [], "ارفع ملف PDF للأوراق المصححة أولًا."
    try:
        pages = to_pages(files)
    except Exception:
        return gr.update(), [], "تعذّر فتح الملف. تأكد أنه ملف PDF أو صور."
    ppp = max(1, int(to_num(ppp, 1) or 1))
    files = pages[::ppp]  # جدول التظليل في الصفحة الأولى من كل ورقة
    if not key:
        return gr.update(), [], "أكمل نموذج الإجابة أولًا."
    mcq = [k for k in key if not k["essay"]]
    cols = ["الورقة", "رقم الطالب في الكشف", "الاسم"] + [f"س{k['q']}" for k in key] + ["ملاحظات"]
    rows, gallery = [], []
    for i, f in enumerate(files):
        progress((i + 1) / len(files), desc=f"قراءة الورقة {i + 1} من {len(files)}")
        path = f if isinstance(f, str) else f.name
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
    msg = (f"عدد الأوراق المقروءة: {R.ar(len(files))}. راجع الجدول: كل ورقة رُبطت بالاسم الذي في نفس ترتيبها في الكشف. "
           "قارن صورة الاسم بالاسم في الجدول، وصحّح «رقم الطالب في الكشف» إن اختلف.")
    if len(files) != len(names):
        msg += f" عدد الأوراق ({R.ar(len(files))}) لا يساوي عدد الأسماء ({R.ar(len(names))})، ومن لا ورقة له يُعدّ غائبًا."
    return df, gallery, msg


# ---------- الخطوة ٢: التقرير ----------
def make_report(gender, stage, grade, subject, subj_other, ttype, sem,
                names_text, key_df, review_df, actions_text, reviewed):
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
                    # تظليل مزدوج دون شطب: يُحتسب صحيحًا إن كان أحدهما الصحيح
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

    meta = dict(gender="F" if gender == "بنات" else "M", stage=stage, grade=grade,
                subject=(subj_other.strip() or "المادة") if subject == "أخرى" else subject,
                ttype=ttype, sem=sem)
    st = R.compute(names, key, scores)
    acts = [a.strip() for a in (actions_text or "").splitlines() if a.strip()] or R.suggest_actions(st, meta["gender"])
    pdf = R.build_pdf(meta, st, acts)
    pages = R.pdf_to_pngs(pdf, 2.0)
    base = f"تحليل_{meta['ttype']}_{meta['subject']}_{grade}_{stage}".replace(" ", "_")
    out = tempfile.mkdtemp()
    paths = []
    for ext, data in (("pdf", pdf), ("docx", R.build_docx(pages)), ("png", R.build_png(pages))):
        p = os.path.join(out, f"{base}.{ext}")
        with open(p, "wb") as fh:
            fh.write(data)
        paths.append(p)
    preview = [p.resize((p.width // 2, p.height // 2)) for p in pages]
    return "✓ صدر التقرير. حمّل الملف المناسب.", paths, preview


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
                    k["q"]: (min(max(to_num(row.get(f"س{k['q']}"), 0) or 0, 0), k["marks"]) if k["essay"]
                             else (k["marks"] if k["answer"] and k["answer"] in letters(row.get(f"س{k['q']}", "")) else 0))
                    for k in key}
    if not key or not scores:
        return ""
    return "\n".join(R.suggest_actions(R.compute(names, key, scores), "F" if gender == "بنات" else "M"))


CSS = """
.gradio-container { direction: rtl; font-family: 'Times New Roman', 'Amiri', serif !important; max-width: 1100px !important; }
.gradio-container * { font-family: inherit; }
.note { border-right: 4px solid #b3261e; background: #fbe9e7; padding: 10px 14px; border-radius: 6px; color: #1c2a26; }
.foot { text-align: center; color: #5d6b66; font-size: 14px; line-height: 1.8; }
.gradio-container table, .gradio-container .table-wrap { direction: ltr; }
"""

with gr.Blocks(title="محلل الاختبار – مدارس سهما", delete_cache=(1800, 1800)) as demo:
    gr.Markdown("# محلل الاختبار – مدارس سهما\nيقرأ جدول «نموذج التظليل» من صور الأوراق، ويحلل النتائج حسب المهارة والسؤال، ويصدر التقرير من صفحتين.")

    with gr.Group():
        gr.Markdown("### ١. بيانات الاختبار")
        with gr.Row():
            gender = gr.Radio(["بنات", "بنين"], value="بنات", label="القسم")
            stage = gr.Dropdown(list(GRADES), value="ابتدائي", label="المرحلة")
            grade = gr.Dropdown(GRADES["ابتدائي"], value="أول", label="الصف")
            sem = gr.Dropdown(SEMS, value=SEMS[0], label="الفصل الدراسي")
        with gr.Row():
            subject = gr.Dropdown(SUBJECTS, value="لغتي", label="المادة")
            subj_other = gr.Textbox(label="اسم المادة (إن اخترت «أخرى»)")
            ttype = gr.Dropdown(TTYPES, value=TTYPES[0], label="نوع الاختبار")
        stage.change(lambda s: gr.update(choices=GRADES[s], value=GRADES[s][0]), stage, grade)

    with gr.Group():
        gr.Markdown("### ٢. كشف الأسماء ونموذج الإجابة")
        names_text = gr.Textbox(lines=8, label="أسماء الصف بترتيب الكشف (اسم في كل سطر)",
                                placeholder="الصق الأسماء هنا")
        with gr.Row():
            qcount = gr.Number(value=10, precision=0, label="عدد الأسئلة")
            mk = gr.Button("إنشاء جدول الأسئلة", size="sm")
        key_df = gr.Dataframe(value=default_key(10), headers=KEY_COLS, interactive=True, wrap=True,
                              label="نموذج الإجابة: المهارة مهارة حقيقية لا اسم درس، والأسئلة التي تقيس الشيء نفسه تأخذ اسم المهارة نفسه")
        mk.click(default_key, qcount, key_df)
        with gr.Row():
            key_file = gr.File(file_types=[".docx", ".pdf", "image"],
                               label="نموذج الإجابة (Word أو PDF أو صورة): يُقرأ منه رقم السؤال والإجابة والمهارة")
            key_file_btn = gr.Button("قراءة نموذج الإجابة", size="sm")
        with gr.Row():
            key_img = gr.File(file_types=[".pdf", "image"], label="أو صورة ورقة إجابة مظللة بالإجابات الصحيحة (للإجابات فقط)")
            key_btn = gr.Button("قراءة الإجابات من ورقة التظليل", size="sm")
        key_msg = gr.Markdown()
        key_file_btn.click(read_key_file, key_file, [key_df, key_msg])
        key_btn.click(read_key_image, [key_img, key_df], [key_df, key_msg])

    with gr.Group():
        gr.Markdown("### ٣. الأوراق المصححة")
        gr.Markdown("ارفع **ملف PDF واحدًا** فيه كل الأوراق **بنفس ترتيب كشف الأسماء** (أو صورًا بالترتيب).")
        with gr.Row():
            files = gr.File(file_count="multiple", file_types=[".pdf", "image"], label="ملف PDF للأوراق المصححة")
            ppp = gr.Number(value=1, precision=0, minimum=1, label="عدد صفحات الورقة الواحدة في الملف")
        read_btn = gr.Button("قراءة الأوراق", variant="primary")
        read_msg = gr.Markdown()

    with gr.Group():
        gr.Markdown("### ٤. المراجعة قبل الإصدار")
        gr.HTML("<div class='note'><b>ملاحظة مهمة قبل التحميل:</b> تُراجَع الأسماء والدرجات المقروءة مع كشف الدرجات الورقي سطرًا سطرًا. "
                "وأي اسم غير واضح الخط يُوضَّح أولًا، ولا يصدر التقرير قبل توضيحه.</div>")
        gallery = gr.Gallery(label="خانة الاسم في كل ورقة", columns=2, height="auto", object_fit="contain")
        review = gr.Dataframe(interactive=True, wrap=True,
                              label="الإجابات المقروءة: يمكن تعديل أي خانة. أسئلة الاختيار بحرف (A B C D)، والمقالي بالدرجة")
        read_btn.click(read_papers, [files, ppp, names_text, key_df], [review, gallery, read_msg])

    with gr.Group():
        gr.Markdown("### ٥. التقرير")
        with gr.Row():
            sug = gr.Button("اقتراح الإجراءات", size="sm")
        actions = gr.Textbox(lines=5, label="الإجراءات المقترحة (إجراء في كل سطر، ويمكن تعديلها؛ إن تُركت فارغة تُقترح تلقائيًا)")
        sug.click(suggest, [names_text, key_df, review, gender], actions)
        reviewed = gr.Checkbox(label="راجعتُ الأسماء والدرجات مع كشف الدرجات، وكل الأسماء واضحة.")
        go = gr.Button("إصدار التقرير", variant="primary")
        status = gr.Markdown()
        out_files = gr.File(label="تحميل: PDF وWord وصورة", file_count="multiple")
        preview = gr.Gallery(label="معاينة التقرير", columns=2, height="auto", object_fit="contain")
        go.click(make_report, [gender, stage, grade, subject, subj_other, ttype, sem,
                               names_text, key_df, review, actions, reviewed], [status, out_files, preview])

    gr.HTML("<div class='foot'>جميع الحقوق محفوظة © مدارس سهما الأهلية – الإشراف الأكاديمي والجودة ١٤٤٨هـ<br>"
            "يُستخدم هذا التطبيق لأغراض تعليمية داخل المدرسة، وتُعالَج الصور لإصدار التقرير فقط ولا يحفظها التطبيق.</div>")

if __name__ == "__main__":
    demo.launch(css=CSS, theme=gr.themes.Soft(primary_hue="green"))
