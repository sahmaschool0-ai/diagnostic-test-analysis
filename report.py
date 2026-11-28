"""إصدار تقرير تحليل الاختبار بنموذج مدارس سهما المعتمد (صفحتان: PDF وWord وصورة)."""
import html
import io

from common import num_str as num
from common import pct1, pct_round, score_question  # noqa: F401  (score_question لإعادة الاستخدام)

try:  # WeasyPrint يحتاج مكتبات النظام (pango)؛ نؤجل الخطأ إلى لحظة بناء PDF برسالة واضحة
    from weasyprint import HTML
except Exception as _exc:  # pragma: no cover
    HTML = None
    _WEASY_ERR = _exc

AR = "٠١٢٣٤٥٦٧٨٩"
GRADES = ["ممتاز", "جيد جدًا", "جيد", "مقبول", "دعم"]
W = {
    "F": dict(
        students="الطالبات",
        got="الحاصلات",
        name_col="اسم الطالبة",
        tested="الطالبات المختبرات",
        need="طالبات يحتجن دعمًا",
        absent="غائبة",
        not_tested_title="لم يختبرن",
        excel="الحاصلات على تقدير ممتاز",
        peers="الزميلات",
        them="إشراكهن",
        none="لا توجد طالبات بحاجة إلى دعم في هذه المهارة",
        support_label="يحتاج دعمًا",
    ),
    "M": dict(
        students="الطلاب",
        got="الحاصلين",
        name_col="اسم الطالب",
        tested="الطلاب المختبرون",
        need="طلاب يحتاجون دعمًا",
        absent="غائب",
        not_tested_title="لم يختبروا",
        excel="الحاصلين على تقدير ممتاز",
        peers="الزملاء",
        them="إشراكهم",
        none="لا يوجد طلاب بحاجة إلى دعم في هذه المهارة",
        support_label="يحتاج دعمًا",
    ),
}


def ar(v):
    return "".join(AR[int(c)] if c.isdigit() else ("٫" if c == "." else c) for c in str(v))


def e(s):
    return html.escape(str(s))


def grade_of(p):
    if p >= 90:
        return "ممتاز"
    if p >= 80:
        return "جيد جدًا"
    if p >= 65:
        return "جيد"
    if p >= 50:
        return "مقبول"
    return "دعم"


def followup_of(p):
    if p >= 90:
        return "إثراء"
    if p >= 65:
        return "تعزيز"
    if p >= 50:
        return "دعم داخل الفصل"
    return "متابعة فردية"


def short_q_label(skill_name: str, q_num: str) -> str:
    if not skill_name:
        return ""
    clean = skill_name.split("(")[0].strip()
    words = [w for w in clean.split() if len(w) > 1 and not w.isdigit()]
    return " ".join(words[:2]) if words else clean[:12]


def compute(names, key, scores, student_answers=None):
    mx = sum(k["marks"] for k in key)
    rows = []
    absent_names = []

    for n in names:
        if n not in scores:
            rows.append(dict(name=n, absent=True))
            absent_names.append(n)
            continue

        earned_map = scores[n]
        s = sum(earned_map.get(k["q"], 0) for k in key)
        p = (s / mx * 100) if mx else 0.0
        g = grade_of(p)

        wrong_qs = [str(k["q"]) for k in key if earned_map.get(k["q"], 0) < k["marks"]]

        rows.append(
            dict(
                name=n,
                absent=False,
                sum=s,
                pct=p,
                grade=g,
                followup=followup_of(p),
                wrong_qs=wrong_qs,
            )
        )

    tested_rows = [r for r in rows if not r["absent"]]

    skills = []
    for k in key:
        nm = k["skill"] or "بدون مهارة"
        sk = next((x for x in skills if x["name"] == nm), None)
        if not sk:
            sk = dict(name=nm, qs=[], q_nums=[], max=0.0)
            skills.append(sk)
        sk["qs"].append(k)
        if str(k["q"]) not in sk["q_nums"]:
            sk["q_nums"].append(str(k["q"]))
        sk["max"] += k["marks"]

    for sk in skills:
        weak_list = []
        for r in tested_rows:
            nm_student = r["name"]
            earned_sk = sum(scores[nm_student].get(k["q"], 0) for k in sk["qs"])
            if sk["max"] > 0 and (earned_sk / sk["max"]) < 0.5:
                weak_list.append(nm_student)
        sk["weak"] = weak_list
        sk["mastery"] = ((len(tested_rows) - len(weak_list)) / len(tested_rows) * 100) if tested_rows else 0.0
        sk["label_with_q"] = f"{sk['name']} (س{', '.join(sk['q_nums'])})" if sk["q_nums"] else sk["name"]

    qs = []
    for k in key:
        q_id = k["q"]
        q_pct = (
            sum(scores[r["name"]].get(q_id, 0) for r in tested_rows) / (len(tested_rows) * k["marks"]) * 100
            if tested_rows and k["marks"]
            else 0.0
        )
        qs.append(
            dict(
                q=q_id,
                pct=q_pct,
                skill=k.get("skill", ""),
                short_label=short_q_label(k.get("skill", ""), str(q_id)),
            )
        )

    dist = [dict(g=g, n=sum(1 for r in tested_rows if r["grade"] == g)) for g in GRADES]
    avg = (sum(r["pct"] for r in tested_rows) / len(tested_rows)) if tested_rows else 0.0
    pas = (sum(1 for r in tested_rows if r["pct"] >= 50) / len(tested_rows) * 100) if tested_rows else 0.0
    need = sum(1 for r in tested_rows if r["pct"] < 50)

    return dict(
        max=mx,
        rows=rows,
        T=tested_rows,
        absent_names=absent_names,
        skills=skills,
        qs=qs,
        dist=dist,
        avg=avg,
        pas=pas,
        need=need,
    )


def suggest_actions(st, gender):
    w = W[gender]
    actions = []
    low_skills = [s for s in sorted(st["skills"], key=lambda x: x["mastery"]) if s["mastery"] < 60]
    for s in low_skills[:2]:
        actions.append(
            f"مراجعة مهارة «{s['label_with_q']}» ({pct1(s['mastery'])}) بأمثلة تطبيقية وتدريب قصير داخل الحصة."
        )
    low_qs = [q for q in sorted(st["qs"], key=lambda x: x["pct"]) if q["pct"] < 50]
    if low_qs:
        q_nums = "، ".join(str(x["q"]) for x in low_qs[:3])
        actions.append(f"مناقشة الأسئلة ذات النسبة المنخفضة ({q_nums}) مع {w['students']} ومعالجة أسباب الأخطاء الشائعة.")
    if st["need"] > 0:
        actions.append(
            f"متابعة {w['students']} {w['got']} على أقل من 50% ({st['need']}) بخطة دعم قصيرة وإعادة التقييم."
        )
    if st["dist"][0]["n"] > 0:
        actions.append(
            f"تكليف {w['excel']} بمهام إثرائية، و{w['them']} في دعم {w['peers']} ضمن مجموعات تعاونية."
        )
    return actions or ["الاستمرار في تعزيز المهارات المتقنة بأنشطة إثرائية وتطبيقات متنوعة."]



def _svg_bars(vals, labels, colors, ymax, width_mm, ch_mm, thresh=None, val_txt=None, val_cols=None):
    """عمودي بسيط بـ SVG (يعمل في كل إصدارات WeasyPrint والمتصفحات)."""
    n = max(len(vals), 1)
    lab_h = 0.0
    top = 4.5
    plot_h = ch_mm - top
    total_h = ch_mm + lab_h
    slot = width_mm / n
    bw = slot * 0.62
    o = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width_mm:.1f}mm' height='{total_h:.1f}mm' "
         f"viewBox='0 0 {width_mm:.2f} {total_h:.2f}' style='display:block'>"]
    o.append(f"<line x1='0' y1='{ch_mm:.2f}' x2='{width_mm:.2f}' y2='{ch_mm:.2f}' stroke='#889690' stroke-width='0.3'/>")
    for i, v in enumerate(vals):
        # الأعمدة من اليمين لليسار (RTL)
        cx = width_mm - slot * (i + 0.5)
        h = max(v / ymax * plot_h, 0.3) if ymax else 0.3
        col = colors[i]
        o.append(f"<rect x='{cx - bw / 2:.2f}' y='{ch_mm - h:.2f}' width='{bw:.2f}' height='{h:.2f}' fill='{col}'/>")
        t = val_txt[i] if val_txt else str(v)
        vc = val_cols[i] if val_cols else "#1a2421"
        o.append(f"<text x='{cx:.2f}' y='{ch_mm - h - 0.8:.2f}' font-size='2.5' font-weight='bold' text-anchor='middle' "
                 f"fill='{vc}' font-family='Times New Roman, Amiri, serif'>{e(t)}</text>")
    if thresh is not None:
        y = ch_mm - thresh / ymax * plot_h
        o.append(f"<line x1='0' y1='{y:.2f}' x2='{width_mm:.2f}' y2='{y:.2f}' stroke='#7a8882' stroke-width='0.3' stroke-dasharray='1.2 0.8'/>")
    o.append("</svg>")
    o.append(f"<table class='vlab' style='width:{width_mm:.1f}mm'><tr>")
    for lines in labels:
        o.append("<td>" + "<br>".join(e(x) for x in lines) + "</td>")
    o.append("</tr></table>")
    return "".join(o)

CSS_TEMPLATE = """
@page {
  size: A4;
  margin: 7mm 8.5mm 12mm 8.5mm;
  @bottom-center {
    content: "@FOOT@ — صفحة " counter(page) " من " counter(pages);
    font-family: 'Times New Roman', 'Amiri', serif;
    font-size: 7.8pt; color: #64736d; direction: rtl;
  }
}
* { box-sizing: border-box; }
body { margin: 0; font-family: 'Times New Roman', 'Amiri', serif; color: #1a2421; direction: rtl; background: #fff; }
table { font-size: inherit; }
.p1 { page-break-after: always; }

.top-bar { display: flex; justify-content: space-between; align-items: center; border-bottom: 1.5pt solid #255c43; padding-bottom: 1.2mm; font-size: 8.8pt; color: #3b4b45; }
.doc-title { text-align: center; font-size: 13pt; font-weight: 700; margin: 1.8mm 0 0.8mm; color: #14221c; }
.prep-by { text-align: center; font-size: 9pt; color: #4a5953; margin-bottom: 2mm; }

.kpis { display: flex; margin-bottom: 2mm; }
.kpi { flex: 1; border: 0.7pt solid #cfd8d4; border-radius: 1.5mm; text-align: center; padding: 1.2mm 1mm; background: #fcfdfd; }
.kpi + .kpi { margin-right: 2mm; }
.kpi b { display: block; font-size: 14.5pt; color: #14221c; }
.kpi span { font-size: 8.8pt; color: #45544e; }

.panel { border: 0.7pt solid #d4dcd8; border-radius: 1.5mm; padding: 1.8mm 2.2mm; margin-bottom: 2mm; background: #fff; page-break-inside: avoid; }
.panel-title { font-size: 10pt; font-weight: 700; margin: 0 0 1.2mm; color: #1b2e26; }

.skill-row { display: flex; align-items: center; margin: 0.9mm 0; font-size: @F_SKILL@pt; }
.skill-name { width: 82mm; }
.skill-track { flex: 1; height: 3.8mm; background: #eef1f0; border-radius: 1mm; overflow: hidden; margin: 0 2mm; }
.skill-fill { height: 100%; background: #4f86c6; }
.skill-pct { width: 13mm; text-align: left; font-weight: 700; font-size: 8.6pt; }

.mid-row { display: flex; margin-bottom: 2mm; }
.mid-row .panel { margin-bottom: 0; }
.dist-box { width: 50mm; }
.q-box { flex: 1; margin-right: 2mm; }

.vchart { position: relative; height: @CH@mm; border-bottom: 0.8pt solid #889690; display: flex; align-items: flex-end; padding: 0 1mm; }
.threshold-line { position: absolute; left: 0; right: 0; bottom: @TH@mm; border-top: 0.9pt dashed #7a8882; }
.vcol { flex: 1; min-width: 0; height: @CH@mm; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
.vval { font-size: 7.2pt; font-weight: 700; margin-bottom: 0.5mm; }
.vbar { width: 72%; border-radius: 0.6mm 0.6mm 0 0; }
.vlab { table-layout: fixed; border-collapse: collapse; direction: rtl; margin-top: 0.6mm; }
.vlab td { text-align: center; vertical-align: top; font-size: 7pt; line-height: 1.15; color: #2b3833; padding: 0 0.3mm; word-break: break-word; }
.vlabels { display: flex; padding: 0.7mm 1mm 0; }
.vlabels div { flex: 1; min-width: 0; text-align: center; font-size: 7pt; line-height: 1.15; color: #2b3833; }
.legend-note { text-align: center; font-size: 7.6pt; color: #4c5b55; margin-top: 1mm; }

.actions-list { margin: 0; padding-right: 4.5mm; font-size: @F_ACT@pt; line-height: 1.45; }
.actions-list li { margin-bottom: 0.6mm; }

.p2-title { text-align: center; font-size: 12pt; font-weight: 700; margin: 0 0 1mm; }
.p2-sub { text-align: center; font-size: 8pt; color: #4f5e58; margin-bottom: 1.5mm; }
table.res-tbl { width: 100%; border-collapse: collapse; margin-bottom: 2mm; }
table.res-tbl th, table.res-tbl td { border: 0.6pt solid #9aa8a2; padding: @PAD@mm 1.2mm; text-align: center; }
table.res-tbl th { background: #eef3f1; font-weight: 700; }
table.res-tbl td.nm { text-align: right; }
table.res-tbl tr.low-row td { background: #fbe4ea; }
table.res-tbl tr, table.grp-tbl tr { page-break-inside: avoid; }

table.grp-tbl { width: 100%; border-collapse: collapse; margin-bottom: 1.5mm; }
table.grp-tbl th, table.grp-tbl td { border: 0.6pt solid #9aa8a2; padding: 0.8mm 1.2mm; text-align: right; vertical-align: top; }
table.grp-tbl th { background: #eef3f1; text-align: center; }
table.grp-tbl td.cnt { text-align: center; width: 12mm; font-weight: 700; }

.absent-box { border: 0.7pt solid #c8d2ce; border-radius: 1.5mm; padding: 1.4mm 2mm; background: #fafcfb; line-height: 1.4; page-break-inside: avoid; }
"""


def _css_str(s: str) -> str:
    """نص آمن داخل سلسلة CSS."""
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def _css(doc_title: str, s1: float) -> str:
    ch = round(52.0 * s1, 1)            # ارتفاع منطقة الرسم (مم)
    bar_max = ch - 5.5                  # أعلى عمود = 100% (يترك مكانًا لرقم النسبة)
    return (
        CSS_TEMPLATE.replace("@FOOT@", _css_str(doc_title))
        .replace("@PAD@", "0.8" if s1 >= 0.9 else "0.45")
        .replace("@F_SKILL@", f"{8.8 * s1:.1f}")
        .replace("@F_ACT@", f"{9.0 * s1:.1f}")
        .replace("@CH@", f"{ch}")
        .replace("@TH@", f"{bar_max * 0.5:.2f}")  # خط 50% عند نصف مقياس الأعمدة تمامًا
    )


def _html(meta, st, actions, f2, s1=1.0):
    w = W[meta["gender"]]
    year = meta.get("year") or "١٤٤٨هـ"
    grade_full = f"{meta['grade']} {meta['stage']}"
    prepared_by = meta.get("prepared_by") or "الإشراف الأكاديمي والجودة – مدارس سهما الأهلية"
    header_right = f"مدارس سهما الأهلية – {grade_full} – {w['students']} | الإشراف الأكاديمي والجودة"
    header_left = f"{meta['sem']} {year}"
    doc_title = f"تقرير تحليل نتائج {meta['ttype']} – {meta['subject']} – الصف {grade_full} – {year}"

    ch = 52.0 * s1

    h = [f"<html><head><meta charset='utf-8'><style>{_css(doc_title, s1)}</style></head><body>"]

    # ===== الصفحة الأولى =====
    h.append("<div class='p1'>")
    h.append(f"<div class='top-bar'><span>{e(header_right)}</span><span>{e(header_left)}</span></div>")
    h.append(f"<div class='doc-title'>{e(doc_title)}</div>")
    h.append(f"<div class='prep-by'>إعداد: {e(prepared_by)}</div>")

    h.append("<div class='kpis'>")
    for val_txt, lbl_txt in [
        (str(len(st["T"])), w["tested"]),
        (pct1(st["avg"]), "متوسط الدرجات"),
        (pct1(st["pas"]), "نسبة النجاح"),
        (str(st["need"]), w["need"]),
    ]:
        h.append(f"<div class='kpi'><b>{e(val_txt)}</b><span>{e(lbl_txt)}</span></div>")
    h.append("</div>")

    h.append("<div class='panel'><div class='panel-title'>نسبة إتقان المهارات</div>")
    for sk in st["skills"]:
        v = sk["mastery"]
        h.append(
            "<div class='skill-row'>"
            f"<div class='skill-name'>{e(sk['label_with_q'])}</div>"
            "<div class='skill-track'>"
            f"<div class='skill-fill' style='width:{max(min(v, 100.0), 0.5):.2f}%'></div>"
            "</div>"
            f"<div class='skill-pct'>{pct1(v)}</div>"
            "</div>"
        )
    h.append("</div>")

    h.append("<div class='mid-row'>")
    dmax = max([d["n"] for d in st["dist"]] + [1])
    dist_colors = {
        "ممتاز": "#4f86c6", "جيد جدًا": "#6ba3d6", "جيد": "#89bce3",
        "مقبول": "#a9d0eb", "دعم": "#e57373",
    }
    page_w = 210 - 17.0
    dist_w = 50 - 2 * 2.2 - 0.4
    q_w = page_w - 50 - 2 - 2 * 2.2 - 0.4
    dvals = [d["n"] for d in st["dist"]]
    h.append(f"<div class='panel dist-box'><div class='panel-title'>توزيع {w['students']} حسب التقدير</div>")
    h.append(_svg_bars(
        dvals,
        [[(w["support_label"] if d["g"] == "دعم" else d["g"])] for d in st["dist"]],
        [dist_colors.get(d["g"], "#4f86c6") for d in st["dist"]],
        dmax, dist_w, ch,
    ))
    h.append("</div>")

    qvals = [max(0.0, min(q["pct"], 100.0)) for q in st["qs"]]
    qcols = ["#4f86c6" if v >= 50.0 else "#e57373" for v in qvals]
    h.append("<div class='panel q-box'><div class='panel-title'>نسبة الإجابة الصحيحة لكل سؤال</div>")
    h.append(_svg_bars(
        qvals,
        [[f"س{q['q']}"] + ([q["short_label"]] if q["short_label"] else []) for q in st["qs"]],
        qcols, 100.0, q_w, ch, thresh=50.0,
        val_txt=[f"{pct_round(v)}%" for v in qvals], val_cols=qcols,
    ))
    h.append("<div class='legend-note'>الأحمر: أقل من 50% — الأزرق: 50% فأكثر (الخط المتقطع: 50%)</div></div>")
    h.append("</div>")

    h.append("<div class='panel'><div class='panel-title'>الإجراءات المقترحة</div><ol class='actions-list'>")
    for act in actions:
        h.append(f"<li>{e(act)}</li>")
    h.append("</ol></div>")
    h.append("</div>")  # p1

    # ===== الصفحة الثانية (تتدفق إلى صفحات إضافية عند الحاجة بدل القص) =====
    h.append(f"<div class='p2' style='font-size:{f2}pt'>")
    h.append(f"<div class='p2-title'>نتائج {w['students']}</div>")
    h.append(
        "<div class='p2-sub'>الإتقان: إجابة السؤال الخاص بالمهارة إجابة صحيحة. "
        "المظلل بالوردي: أقل من 50% من الدرجة.</div>"
    )
    h.append(
        "<table class='res-tbl'><thead><tr>"
        f"<th>م</th><th>{e(w['name_col'])}</th><th>الدرجة</th><th>النسبة</th>"
        "<th>الأسئلة الخاطئة</th><th>التقدير</th><th>المتابعة</th>"
        "</tr></thead><tbody>"
    )
    for idx_r, r in enumerate(st["T"], 1):
        row_cls = " class='low-row'" if r["pct"] < 50 else ""
        wrong_str = "، ".join(r["wrong_qs"]) if r["wrong_qs"] else "لا يوجد"
        disp_grade = w["support_label"] if r["grade"] == "دعم" else r["grade"]
        h.append(
            f"<tr{row_cls}><td>{idx_r}</td><td class='nm'>{e(r['name'])}</td>"
            f"<td>{num(r['sum'])}/{num(st['max'])}</td><td>{pct_round(r['pct'])}%</td>"
            f"<td>{e(wrong_str)}</td><td>{e(disp_grade)}</td><td>{e(r['followup'])}</td></tr>"
        )
    h.append("</tbody></table>")

    h.append("<div class='p2-title' style='font-size:1.1em;margin-top:1.5mm'>مجموعات الدعم حسب المهارة</div>")
    h.append(f"<table class='grp-tbl'><thead><tr><th>المهارة</th><th>العدد</th><th>{e(w['students'])}</th></tr></thead><tbody>")
    for sk in st["skills"]:
        weak_txt = "، ".join(sk["weak"]) if sk["weak"] else w["none"]
        h.append(
            f"<tr><td>{e(sk['label_with_q'])}</td><td class='cnt'>{len(sk['weak'])}</td><td>{e(weak_txt)}</td></tr>"
        )
    h.append("</tbody></table>")

    abs_list = st.get("absent_names", [])
    abs_names_str = "، ".join(abs_list) if abs_list else "لا يوجد"
    h.append(
        f"<div class='absent-box'><b>{w['not_tested_title']} ({len(abs_list)}):</b> {e(abs_names_str)}</div>"
    )
    h.append("</div></body></html>")
    return "".join(h)


# (تصغير الصفحة الأولى، خط الصفحة الثانية) من الأكبر إلى الأصغر
_SCALES = [(1.0, 8.5), (1.0, 8.0), (0.95, 7.5), (0.9, 7.0), (0.85, 6.5), (0.8, 6.0), (0.75, 5.6)]


def build_pdf(meta, st, actions):
    """يبني PDF من صفحتين متى أمكن بخط مقروء؛ وإلا تتدفق الجداول لصفحات إضافية (لا قص للصفوف)."""
    if HTML is None:
        raise RuntimeError(f"تعذر تحميل WeasyPrint: {_WEASY_ERR}")
    for s1, f2 in _SCALES:
        doc = HTML(string=_html(meta, st, actions, f2, s1)).render()
        if len(doc.pages) <= 2:
            return doc.write_pdf()
    # فصل كبير: خط مقروء وتتدفق الصفوف على صفحات إضافية مع تكرار رأس الجدول
    return HTML(string=_html(meta, st, actions, 7.5, 0.9)).render().write_pdf()


def pdf_to_pngs(pdf_bytes, scale=2.0):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_bytes)
    return [pdf[i].render(scale=scale).to_pil() for i in range(len(pdf))]


def build_png(pages):
    from PIL import Image

    gap = 24
    w_p, h_p = pages[0].size
    out = Image.new("RGB", (w_p, h_p * len(pages) + gap * (len(pages) - 1)), (201, 209, 205))
    for i, p in enumerate(pages):
        out.paste(p, (0, i * (h_p + gap)))
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def build_docx(pages):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Mm(0)
    sec.header_distance = sec.footer_distance = Mm(0)
    for i, p in enumerate(pages):
        buf = io.BytesIO()
        p.save(buf, "PNG")
        buf.seek(0)
        para = doc.paragraphs[0] if i == 0 and doc.paragraphs else doc.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = pf.space_after = 0
        if i:
            pf.page_break_before = True
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.add_run().add_picture(buf, width=Mm(208))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
