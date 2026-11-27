"""حساب نتائج الاختبار وإصدار تقرير التحليل (PDF ثم Word وصورة) بنموذج مدارس سهما."""
import base64
import html
import io
import os

from weasyprint import HTML

HERE = os.path.dirname(os.path.abspath(__file__))
AR = "٠١٢٣٤٥٦٧٨٩"
GRADES = ["ممتاز", "جيد جدًا", "جيد", "مقبول", "دعم"]
SECTION = {"ابتدائي": "القسم الابتدائي", "متوسط": "القسم المتوسط", "ثانوي": "القسم الثانوي"}
W = {
    "F": dict(students="الطالبات", tested="الطالبات المختبرات", need="من يحتجن دعمًا", absent="غائبة",
              excel="الحاصلات على تقدير ممتاز", peers="الزميلات", them="إشراكهن",
              none="لا توجد طالبات بحاجة إلى دعم في هذه المهارة"),
    "M": dict(students="الطلاب", tested="الطلاب المختبرون", need="من يحتاجون دعمًا", absent="غائب",
              excel="الحاصلين على تقدير ممتاز", peers="الزملاء", them="إشراكهم",
              none="لا يوجد طلاب بحاجة إلى دعم في هذه المهارة"),
}


def ar(v):
    return "".join(AR[int(c)] if c.isdigit() else ("٫" if c == "." else c) for c in str(v))


def pct1(v):
    """نسبة بكسر عشري واحد دون تقريب لأقرب رقم صحيح."""
    return ar(f"{int(v * 10 + 1e-9) / 10:.1f}") + "٪"


def num(v):
    return ar(int(v)) if float(v).is_integer() else ar(f"{v:g}")


def e(s):
    return html.escape(str(s))


def grade_of(p):
    return "ممتاز" if p >= 90 else "جيد جدًا" if p >= 80 else "جيد" if p >= 65 else "مقبول" if p >= 50 else "دعم"


def compute(names, key, scores):
    """names: قائمة الأسماء بترتيب الكشف. key: [{q, marks, skill}].
    scores: {name: {q: earned}} للحاضرين فقط."""
    mx = sum(k["marks"] for k in key)
    rows = []
    for n in names:
        if n not in scores:
            rows.append(dict(name=n, absent=True))
            continue
        s = sum(scores[n].get(k["q"], 0) for k in key)
        p = s / mx * 100 if mx else 0
        rows.append(dict(name=n, absent=False, sum=s, pct=p, grade=grade_of(p)))
    T = [r for r in rows if not r["absent"]]
    skills = []
    for k in key:
        nm = k["skill"] or "بدون مهارة"
        sk = next((x for x in skills if x["name"] == nm), None)
        if not sk:
            sk = dict(name=nm, qs=[], max=0)
            skills.append(sk)
        sk["qs"].append(k)
        sk["max"] += k["marks"]
    for sk in skills:
        sk["weak"] = [r["name"] for r in T
                      if sk["max"] and sum(scores[r["name"]].get(k["q"], 0) for k in sk["qs"]) / sk["max"] < 0.5]
        sk["mastery"] = (len(T) - len(sk["weak"])) / len(T) * 100 if T else 0
    qs = [dict(q=k["q"], pct=(sum(scores[r["name"]].get(k["q"], 0) for r in T) / (len(T) * k["marks"]) * 100
                              if T and k["marks"] else 0)) for k in key]
    dist = [dict(g=g, n=sum(1 for r in T if r["grade"] == g)) for g in GRADES]
    avg = sum(r["pct"] for r in T) / len(T) if T else 0
    pas = sum(1 for r in T if r["pct"] >= 50) / len(T) * 100 if T else 0
    return dict(max=mx, rows=rows, T=T, skills=skills, qs=qs, dist=dist, avg=avg, pas=pas,
                need=sum(1 for r in T if r["pct"] < 50))


def suggest_actions(st, gender):
    w = W[gender]
    L = []
    for s in sorted(st["skills"], key=lambda x: x["mastery"]):
        if s["mastery"] < 80 and len(L) < 3:
            L.append(f"مراجعة مهارة «{s['name']}» بأمثلة متدرجة وتدريب قصير داخل الحصة، ثم إعادة قياسها بسؤالين أو ثلاثة.")
    low = [q for q in sorted(st["qs"], key=lambda q: q["pct"])[:2] if q["pct"] < 60]
    if low:
        word = "السؤالين" if len(low) > 1 else "السؤال"
        L.append(f"مناقشة {word} {' و'.join(ar(q['q']) for q in low)} مع {w['students']} وتحليل أسباب الخطأ الشائع فيها.")
    if st["need"]:
        L.append("متابعة مجموعات الدعم الموضحة في الصفحة الثانية بأوراق عمل قصيرة، وتوثيق التقدم أسبوعيًا.")
    if st["dist"][0]["n"]:
        L.append(f"تكليف {w['excel']} بمهام إثرائية، و{w['them']} في مساندة {w['peers']} ضمن مجموعات تعاونية.")
    return L or ["متابعة مستوى الإتقان الحالي بأنشطة إثرائية تحافظ على المهارات المكتسبة."]


def _shade(v):
    return "#b9dfb3" if v >= 80 else "#bcd7f0" if v >= 50 else "#f4dca8"


CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: 'Times New Roman', 'Amiri', serif; color: #111; direction: rtl; }
.page { width: 210mm; height: 297mm; padding: 9mm 10mm; overflow: hidden; page-break-after: always; position: relative; }
.page:last-child { page-break-after: auto; }
.hdr { display: flex; align-items: center; font-weight: 700; font-size: 10.5pt; line-height: 1.55; }
.hdr .side { flex: 1; text-align: center; }
.hdr .logo { width: 32mm; text-align: center; }
.hdr .logo img { height: 24mm; }
hr { border: 0; border-top: 1.6pt solid #2f6f4f; margin: 2mm 0 0; }
.title { text-align: center; font-size: 15pt; font-weight: 700; margin: 2.5mm 0 1mm; }
.sub { text-align: center; font-size: 11.5pt; margin-bottom: 1mm; }
.kpis { display: flex; gap: 3mm; margin: 2mm 0 3mm; }
.kpi { flex: 1; border: 0.6pt solid #c9d3cf; border-radius: 2mm; text-align: center; padding: 1.5mm 0; }
.kpi b { display: block; font-size: 19pt; }
.kpi span { font-size: 10.5pt; }
.box { border: 0.6pt solid #d8e0dc; border-radius: 2mm; padding: 2mm 3mm; margin-bottom: 3mm; }
.box h3 { margin: 0 0 1.5mm; font-size: 11.5pt; }
.hb { display: flex; align-items: center; margin: 1.8mm 0; font-size: 11pt; }
.hb .l { width: 62mm; }
.hb .t { flex: 1; height: 7mm; background: #f2f4f3; position: relative; }
.hb .f { position: absolute; right: 0; top: 0; bottom: 0; border: 0.5pt solid #8aa39a; }
.hb .v { width: 18mm; text-align: left; padding-left: 1mm; }
.row2 { display: flex; gap: 3mm; }
.row2 .box { flex: 1; }
.vb { display: flex; align-items: flex-end; height: 66mm; border-bottom: 0.8pt solid #9aa8a2; gap: 1.5mm; padding: 0 1mm; }
.vb .c { flex: 1; text-align: center; }
.vb .c .bar { width: 70%; margin: 0 auto; border: 0.5pt solid #8aa39a; }
.vb .c .tv { font-size: 8.5pt; margin-bottom: 0.8mm; }
.lbl { display: flex; gap: 1.5mm; padding: 0 1mm; }
.lbl div { flex: 1; text-align: center; font-size: 9pt; margin-top: 1mm; }
ol { margin: 0; padding-right: 6mm; font-size: 11pt; line-height: 1.65; list-style: arabic-indic; }
.p2 table { border-collapse: collapse; width: 100%; }
.p2 th, .p2 td { border: 0.6pt solid #9aa8a2; padding: 0.15em 0.4em; text-align: center; }
.p2 th { background: #eef3f1; }
.p2 td.nm { text-align: right; }
.p2 h3 { margin: 0.5em 0 0.3em; font-size: 1.05em; }
.grp { break-inside: avoid; border: 0.6pt solid #c9d3cf; border-radius: 1.5mm; padding: 0.25em 0.6em; margin-bottom: 0.35em; line-height: 1.5; }
.grp b { display: block; }
"""


def _logo():
    p = os.path.join(HERE, "logo.png")
    if os.path.exists(p):
        return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()
    return ""


def _html(meta, st, actions, f2):
    w = W[meta["gender"]]
    grade_full = f"{meta['grade']} {meta['stage']}"
    right = ["المملكة العربية السعودية", "وزارة التعليم", "إدارة التعليم بمنطقة حائل", "مدارس سهما الأهلية"]
    left = ["الإشراف الأكاديمي والجودة", meta["sem"], "العام الدراسي ١٤٤٨هـ", SECTION[meta["stage"]]]
    logo = _logo()
    h = [f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"]
    # الصفحة الأولى
    h.append("<div class='page'><div class='hdr'><div class='side'>" + "<br>".join(right) + "</div>"
             f"<div class='logo'>{'<img src=' + chr(39) + logo + chr(39) + '>' if logo else ''}</div>"
             "<div class='side'>" + "<br>".join(e(x) for x in left) + "</div></div><hr>")
    h.append(f"<div class='title'>تحليل نتائج {e(meta['ttype'])} – {e(meta['subject'])} – {e(grade_full)}</div>")
    if meta.get("testname"):
        h.append(f"<div class='sub'>{e(meta['testname'])}</div>")
    h.append("<div class='kpis'>")
    for v, t in [(ar(len(st["T"])), w["tested"]), (pct1(st["avg"]), "متوسط الدرجات"),
                 (pct1(st["pas"]), "نسبة النجاح"), (ar(st["need"]), w["need"])]:
        h.append(f"<div class='kpi'><b>{v}</b><span>{t}</span></div>")
    ns = len(st["skills"])
    bar_h = 7 if ns <= 5 else 5.5 if ns <= 8 else 4.2 if ns <= 12 else 3.2
    gap = 1.8 if ns <= 5 else 1.0 if ns <= 8 else 0.5
    lab = 11 if ns <= 8 else 9.5 if ns <= 12 else 8.5
    vb_h = 66 if ns <= 4 else max(34, 66 - (ns - 4) * 4)
    h.append("</div><div class='box'><h3>نسبة إتقان المهارات</h3>")
    for s in st["skills"]:
        v = s["mastery"]
        h.append(f"<div class='hb' style='margin:{gap}mm 0;font-size:{lab}pt'><div class='l'>{e(s['name'])}</div><div class='t' style='height:{bar_h}mm'>"
                 f"<div class='f' style='width:{max(v, 0.3):.2f}%;background:{_shade(v)}'></div></div>"
                 f"<div class='v'>{pct1(v)}</div></div>")
    h.append("</div><div class='row2'>")
    # التوزيع حسب التقدير
    dmax = max([d["n"] for d in st["dist"]] + [1])
    col = {"ممتاز": "#b9dfb3", "جيد جدًا": "#cfe6c4", "جيد": "#bcd7f0", "مقبول": "#dfe6ee", "دعم": "#f4dca8"}
    h.append(f"<div class='box' style='flex:0.75'><h3>توزيع {w['students']} حسب التقدير</h3><div class='vb' style='height:{vb_h}mm'>")
    for d in st["dist"]:
        h.append(f"<div class='c'><div class='tv'>{ar(d['n'])}</div>"
                 f"<div class='bar' style='height:{max(d['n'] / dmax * (vb_h - 12), 0.3):.1f}mm;background:{col[d['g']]}'></div></div>")
    h.append("</div><div class='lbl'>" + "".join(
        f"<div>{'دون ٥٠٪' if d['g'] == 'دعم' else d['g']}</div>" for d in st["dist"]) + "</div></div>")
    # كل سؤال
    nq = len(st["qs"])
    fs = 8.5 if nq <= 12 else 7 if nq <= 20 else 5.5
    h.append(f"<div class='box'><h3>نسبة الإجابة الصحيحة لكل سؤال</h3><div class='vb' style='height:{vb_h}mm'>")
    for q in st["qs"]:
        t = pct1(q["pct"]) if nq <= 12 else ar(int(q["pct"]))
        h.append(f"<div class='c'><div class='tv' style='font-size:{fs}pt'>{t}</div>"
                 f"<div class='bar' style='height:{max(q['pct'] * (vb_h - 12) / 100, 0.3):.1f}mm;background:{_shade(q['pct'])}'></div></div>")
    h.append("</div><div class='lbl'>" + "".join(
        f"<div style='font-size:{fs + 0.5}pt'>س{ar(q['q'])}</div>" for q in st["qs"]) + "</div></div></div>")
    h.append("<div class='box'><h3>الإجراءات المقترحة</h3><ol>" +
             "".join(f"<li>{e(a)}</li>" for a in actions) + "</ol></div></div>")
    # الصفحة الثانية
    h.append(f"<div class='page'><div class='p2' style='font-size:{f2}pt'>"
             f"<div class='title' style='font-size:1.15em'>نتائج {w['students']} ومجموعات الدعم حسب المهارة</div>"
             "<table><tr><th>م</th><th>الاسم</th><th>الدرجة</th><th>النسبة</th><th>التقدير</th></tr>")
    for i, r in enumerate(st["rows"], 1):
        if r["absent"]:
            h.append(f"<tr><td>{ar(i)}</td><td class='nm'>{e(r['name'])}</td><td>—</td><td>—</td><td>{w['absent']}</td></tr>")
        else:
            g = "بحاجة إلى دعم" if r["grade"] == "دعم" else r["grade"]
            h.append(f"<tr><td>{ar(i)}</td><td class='nm'>{e(r['name'])}</td><td>{num(r['sum'])} / {num(st['max'])}</td>"
                     f"<td>{pct1(r['pct'])}</td><td>{g}</td></tr>")
    h.append("</table><h3>مجموعات الدعم حسب المهارة</h3>")
    if len(st["skills"]) > 4:
        h.append("<div style='columns:2;column-gap:4mm'>")
    for s in st["skills"]:
        h.append(f"<div class='grp'><b>{e(s['name'])} (الإتقان {pct1(s['mastery'])})</b>"
                 f"{e('، '.join(s['weak'])) if s['weak'] else w['none']}</div>")
    if len(st["skills"]) > 4:
        h.append("</div>")
    h.append("</div></div></body></html>")
    return "".join(h)


def build_pdf(meta, st, actions):
    """أكبر خط للصفحة الثانية يبقي التقرير صفحتين."""
    last = None
    for f2 in [22, 20, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9.5, 9, 8.5, 8, 7.5, 7]:
        doc = HTML(string=_html(meta, st, actions, f2)).render()
        last = doc
        if len(doc.pages) <= 2:
            return doc.write_pdf()
    return last.write_pdf()


def pdf_to_pngs(pdf_bytes, scale=2.0):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(pdf_bytes)
    return [pdf[i].render(scale=scale).to_pil() for i in range(len(pdf))]


def build_png(pages):
    from PIL import Image
    gap = 24
    W_, H_ = pages[0].size
    out = Image.new("RGB", (W_, H_ * len(pages) + gap * (len(pages) - 1)), (201, 209, 205))
    for i, p in enumerate(pages):
        out.paste(p, (0, i * (H_ + gap)))
    b = io.BytesIO()
    out.save(b, "PNG")
    return b.getvalue()


def build_docx(pages):
    from docx import Document
    from docx.shared import Mm
    d = Document()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Mm(0)
    sec.header_distance = sec.footer_distance = Mm(0)
    for i, p in enumerate(pages):
        b = io.BytesIO()
        p.save(b, "PNG")
        b.seek(0)
        para = d.paragraphs[0] if i == 0 and d.paragraphs else d.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = pf.space_after = 0
        if i:
            pf.page_break_before = True
        para.add_run().add_picture(b, width=Mm(210), height=Mm(296))
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()
