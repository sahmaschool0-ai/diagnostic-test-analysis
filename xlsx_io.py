"""المسار الثاني: نموذج Excel يُنزَّل ثم يُعبَّأ ثم يُرفع ليخرج منه التقرير.

تخطيط ورقة «الإدخال» (ثابت حتى يقرأه التطبيق بلا أخطاء):

    صف 4 : رقم السؤال          | 1 2 3 …            (عمود B عنوان الصف، والأسئلة من عمود D)
    صف 5 : المهارة             | …
    صف 6 : الدرجة              | …
    صف 7 : الإجابة الصحيحة     | A/B/C/D  (اتركيها فارغة للسؤال الذي تُدخلين درجته رقمًا)
    صف 9 : م | الاسم | الحضور (1/0) | إجابة س1 … | المجموع | النسبة
    صف 10…: طالبة في كل صف

الإدخال في خانة الطالبة:
    * سؤال له إجابة صحيحة  ← حرف إجابة الطالبة (A/B/C/D) والتصحيح تلقائي.
    * سؤال بلا إجابة صحيحة ← الدرجة التي نالتها رقمًا (1 أو 0 أو كسر)؛ حدّها الأعلى درجة السؤال.
الحضور: 1 حاضرة، 0 غائبة (الغائبة تُهمل خاناتها).
"""
import io
from typing import Dict, List, Optional, Tuple

from common import LETTER_MAP, letters, to_num

SHEET = "الإدخال"
LBL_Q, LBL_S, LBL_M, LBL_A = "رقم السؤال", "المهارة", "الدرجة", "الإجابة الصحيحة"
R_Q, R_S, R_M, R_A, R_HDR, R_FIRST = 4, 5, 6, 7, 9, 10
C_NAME, C_ATT, C_Q0 = 2, 3, 4  # B, C, D


def _col(n: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(n)


def build_template(names: List[str], key: List[Dict[str, object]], meta: Optional[Dict[str, str]] = None) -> bytes:
    """يبني ملف Excel مجهّزًا بالأسماء ونموذج الإجابة والمهارات والدرجات وصيغ المجموع."""
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    meta = meta or {}
    n = len(key)
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.sheet_view.rightToLeft = True

    green, light, grey = "255C43", "EEF6F1", "E5E8E7"
    thin = Side(style="thin", color="9AA8A2")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    ctr = Alignment(horizontal="center", vertical="center", wrap_text=True)
    rgt = Alignment(horizontal="right", vertical="center", wrap_text=True)
    f_h = Font(name="Times New Roman", bold=True, color="FFFFFF")
    f_b = Font(name="Times New Roman", bold=True)
    f_n = Font(name="Times New Roman")

    last_q = C_Q0 + n - 1
    c_tot, c_pct = last_q + 1, last_q + 2

    title = " – ".join(x for x in [
        "نموذج إدخال نتائج الاختبار", meta.get("ttype", ""), meta.get("subject", ""),
        f"{meta.get('grade', '')} {meta.get('stage', '')}".strip(),
    ] if x)
    ws.cell(1, 1, title).font = Font(name="Times New Roman", bold=True, size=14, color=green)
    ws.cell(2, 1, "عبّئي خانات الطالبات فقط (الخانات البيضاء). الحضور: 1 حاضرة، 0 غائبة. "
                  "حيث توجد إجابة صحيحة اكتبي حرف إجابة الطالبة A/B/C/D، وحيث لا توجد اكتبي الدرجة رقمًا. "
                  "ثم احفظي الملف وارفعيه في التطبيق.").font = Font(name="Times New Roman", color="5D6B66")

    # ---- كتلة المفتاح
    for r, lbl in ((R_Q, LBL_Q), (R_S, LBL_S), (R_M, LBL_M), (R_A, LBL_A)):
        c = ws.cell(r, C_NAME, lbl)
        c.font, c.fill, c.alignment, c.border = f_b, PatternFill("solid", fgColor=light), rgt, box
    for j, k in enumerate(key):
        col = C_Q0 + j
        ans = "" if k.get("essay") else str(k.get("answer") or "")
        for r, v in ((R_Q, k["q"]), (R_S, k.get("skill") or ""), (R_M, k.get("marks") or 1), (R_A, ans)):
            c = ws.cell(r, col, to_num(v, v) if r in (R_Q, R_M) else v)
            c.font = f_b if r in (R_Q, R_A) else f_n
            c.fill, c.alignment, c.border = PatternFill("solid", fgColor=light), ctr, box

    # ---- رأس جدول الطالبات
    heads = {1: "م", C_NAME: "الاسم", C_ATT: "الحضور (1/0)"}
    for j in range(n):
        heads[C_Q0 + j] = f"إجابة س{key[j]['q']}"
    heads[c_tot], heads[c_pct] = "المجموع", "النسبة"
    for col, h in heads.items():
        c = ws.cell(R_HDR, col, h)
        c.font, c.fill, c.alignment, c.border = f_h, PatternFill("solid", fgColor=green), ctr, box

    # ---- الطالبات
    r_last = R_FIRST + max(len(names), 1) - 1
    qa, qz = _col(C_Q0), _col(last_q)
    for i, nm in enumerate(names):
        r = R_FIRST + i
        ws.cell(r, 1, i + 1)
        ws.cell(r, C_NAME, nm)
        ws.cell(r, C_ATT, 1)
        terms = []
        for j in range(n):
            cl = _col(C_Q0 + j)
            terms.append(
                f'IF({cl}${R_A}="",MIN(MAX(N({cl}{r}),0),{cl}${R_M}),IF(UPPER(TRIM({cl}{r}))={cl}${R_A},{cl}${R_M},0))'
            )
        total_f = "+".join(terms) if terms else "0"
        ws.cell(r, c_tot, f'=IF($C{r}=1,{total_f},"")')
        ws.cell(r, c_pct, f'=IF($C{r}=1,{_col(c_tot)}{r}/SUM(${qa}${R_M}:${qz}${R_M}),"")')
        ws.cell(r, c_pct).number_format = "0%"
        for col in range(1, c_pct + 1):
            c = ws.cell(r, col)
            c.font, c.border = f_n, box
            c.alignment = rgt if col == C_NAME else ctr

    # ---- التحقق من المدخلات
    dv_att = DataValidation(type="list", formula1='"1,0"', allow_blank=True, showErrorMessage=True,
                            errorTitle="الحضور", error="اكتبي 1 للحاضرة أو 0 للغائبة.")
    ws.add_data_validation(dv_att)
    dv_att.add(f"{_col(C_ATT)}{R_FIRST}:{_col(C_ATT)}{r_last}")
    for j, k in enumerate(key):
        cl = _col(C_Q0 + j)
        rng = f"{cl}{R_FIRST}:{cl}{r_last}"
        if not k.get("essay") and str(k.get("answer") or ""):
            dv = DataValidation(type="list", formula1='"A,B,C,D"', allow_blank=True, showErrorMessage=True,
                                errorTitle="الإجابة", error="اختاري A أو B أو C أو D.")
        else:
            dv = DataValidation(type="decimal", operator="between", formula1="0", formula2=str(k.get("marks") or 1),
                                allow_blank=True, showErrorMessage=True,
                                errorTitle="الدرجة", error=f"اكتبي رقمًا بين 0 و{k.get('marks') or 1}.")
        ws.add_data_validation(dv)
        dv.add(rng)

    # ---- تلوين: غائبة رمادي، إجابة صحيحة أخضر، خاطئة وردي
    full = f"A{R_FIRST}:{_col(c_pct)}{r_last}"
    ws.conditional_formatting.add(full, FormulaRule(formula=[f"$C{R_FIRST}=0"], fill=PatternFill("solid", bgColor=grey)))
    body = f"{qa}{R_FIRST}:{qz}{r_last}"
    ws.conditional_formatting.add(body, FormulaRule(
        formula=[f'AND($C{R_FIRST}=1,{qa}${R_A}<>"",{qa}{R_FIRST}<>"",UPPER(TRIM({qa}{R_FIRST}))={qa}${R_A})'],
        fill=PatternFill("solid", bgColor="D9EFE2")))
    ws.conditional_formatting.add(body, FormulaRule(
        formula=[f'AND($C{R_FIRST}=1,{qa}${R_A}<>"",{qa}{R_FIRST}<>"",UPPER(TRIM({qa}{R_FIRST}))<>{qa}${R_A})'],
        fill=PatternFill("solid", bgColor="FBE4EA")))

    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 12
    for j in range(n):
        ws.column_dimensions[_col(C_Q0 + j)].width = 13
    ws.column_dimensions[_col(c_tot)].width = 10
    ws.column_dimensions[_col(c_pct)].width = 10
    ws.row_dimensions[R_S].height = 42
    ws.freeze_panes = ws.cell(R_FIRST, C_Q0)

    # ---- ورقة التعليمات
    wi = wb.create_sheet("تعليمات")
    wi.sheet_view.rightToLeft = True
    lines = [
        "طريقة الاستخدام",
        "1) في ورقة «الإدخال» الأسماء والمهارات والدرجات والإجابات الصحيحة جاهزة؛ لا تغيّري أماكن الصفوف والعناوين.",
        "2) عمود «الحضور»: 1 = حاضرة، 0 = غائبة (تُهمل خاناتها ولا تُحتسب في المتوسط).",
        "3) سؤال له إجابة صحيحة: اختاري حرف إجابة الطالبة من القائمة (A/B/C/D)؛ تُصحَّح تلقائيًا ويظهر الصحيح أخضر والخاطئ وردي.",
        "4) سؤال بلا إجابة صحيحة (مقالي أو تصحيح يدوي): اكتبي الدرجة التي نالتها الطالبة رقمًا (1 أو 0 أو 0.5 …).",
        "5) خانة فارغة لطالبة حاضرة = لم تُجب (صفر).",
        "6) يمكنك إضافة طالبة بكتابة اسمها في أول صف فارغ تحت القائمة، أو حذف صف طالبة.",
        "7) احفظي الملف ثم ارفعيه في التطبيق (المسار الثاني: ملف Excel) ليخرج التقرير.",
        "ملاحظة: عمودا «المجموع» و«النسبة» للاطلاع فقط؛ يحسب التطبيق الدرجات بنفسه.",
    ]
    for i, t in enumerate(lines, 1):
        c = wi.cell(i, 1, t)
        c.font = Font(name="Times New Roman", bold=(i == 1), size=13 if i == 1 else 11)
        c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right")
    wi.column_dimensions["A"].width = 110

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ القراءة
_PRESENT = {"1", "1.0", "حاضرة", "حاضر", "ح", "نعم", "present", "p", "yes"}
_ABSENT = {"0", "0.0", "غائبة", "غائب", "غياب", "غ", "لا", "absent", "a", "no"}


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def parse_filled(data: bytes) -> Dict[str, object]:
    """يقرأ ملف Excel المعبّأ.

    يرجع dict:
      names: كل الأسماء (حاضرات وغائبات) بترتيب الملف
      key: قائمة صفوف المفتاح [q, answer, marks, skill] (answer «مقالي» للأسئلة بلا إجابة صحيحة)
      rows: صفوف الحاضرات {name, answers{q: قيمة}}
      notes: ملاحظات للمعلمة
      errors: أخطاء تمنع المتابعة
    """
    from openpyxl import load_workbook

    notes: List[str] = []
    errors: List[str] = []
    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = wb[SHEET] if SHEET in wb.sheetnames else wb.worksheets[0]

    labels: Dict[str, int] = {}
    hdr_row = 0
    for r in range(1, min(ws.max_row, 30) + 1):
        v = _s(ws.cell(r, C_NAME).value)
        if v in (LBL_Q, LBL_S, LBL_M, LBL_A):
            labels[v] = r
        if v == "الاسم" and not hdr_row:
            hdr_row = r
    if LBL_Q not in labels or not hdr_row:
        return dict(names=[], key=[], rows=[], notes=notes,
                    errors=["لم يُعثر على ورقة «الإدخال» بتخطيط النموذج. نزّلي النموذج من التطبيق وعبّئيه دون تغيير الصفوف والعناوين."])

    qcols: List[int] = []
    c = C_Q0
    while _s(ws.cell(labels[LBL_Q], c).value) != "":
        qcols.append(c)
        c += 1
    if not qcols:
        return dict(names=[], key=[], rows=[], notes=notes, errors=["لا توجد أسئلة في صف «رقم السؤال»."])

    key: List[Dict[str, object]] = []
    for c in qcols:
        q = _s(ws.cell(labels[LBL_Q], c).value)
        q = str(int(to_num(q))) if to_num(q) is not None and float(to_num(q)).is_integer() else q
        raw = _s(ws.cell(labels[LBL_A], c).value) if LBL_A in labels else ""
        ans = letters(raw)
        if raw and not ans and "مقال" not in raw:
            notes.append(f"س{q}: الإجابة الصحيحة «{raw}» غير مفهومة (استخدمي A/B/C/D) فعوملت درجةً رقمية.")
        marks = to_num(ws.cell(labels[LBL_M], c).value, 1.0) if LBL_M in labels else 1.0
        key.append(dict(
            q=q, answer=ans if ans else "مقالي", marks=marks if marks and marks > 0 else 1.0,
            skill=_s(ws.cell(labels[LBL_S], c).value) if LBL_S in labels else "",
        ))

    names: List[str] = []
    rows: List[Dict[str, object]] = []
    seen: Dict[str, int] = {}
    for r in range(hdr_row + 1, ws.max_row + 1):
        nm = _s(ws.cell(r, C_NAME).value)
        if not nm:
            continue
        seen[nm] = seen.get(nm, 0) + 1
        if seen[nm] > 1:
            notes.append(f"الاسم «{nm}» مكرر في الملف وأُضيف له رقم تمييز.")
            nm = f"{nm} ({seen[nm]})"
        names.append(nm)
        vals = {k["q"]: ws.cell(r, c).value for k, c in zip(key, qcols)}
        any_ans = any(_s(v) != "" for v in vals.values())
        att = _s(ws.cell(r, C_ATT).value).lower()
        if att in _ABSENT:
            continue
        if att not in _PRESENT and not any_ans:
            continue  # حضور فارغ وبلا إجابات = غائبة
        answers: Dict[str, object] = {}
        for k in key:
            v = vals[k["q"]]
            if k["answer"] == "مقالي":
                n = to_num(v)
                if _s(v) != "" and n is None:
                    notes.append(f"{nm} – س{k['q']}: القيمة «{_s(v)}» ليست رقمًا (تُحتسب صفرًا).")
                answers[k["q"]] = n if n is not None else float("nan")
            else:
                s = _s(v).upper()
                answers[k["q"]] = letters(s) if letters(s) else s
        if not any_ans:
            notes.append(f"{nm}: حاضرة بلا أي إجابة (تُحتسب صفرًا).")
        rows.append(dict(name=nm, answers=answers))

    if not names:
        errors.append("لا توجد أسماء طالبات تحت صف العناوين.")
    elif not rows:
        errors.append("كل الطالبات غائبات أو بلا بيانات.")
    return dict(names=names, key=key, rows=rows, notes=notes, errors=errors)
