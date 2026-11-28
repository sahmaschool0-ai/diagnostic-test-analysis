"""منطق المعالجة (بدون واجهة): قراءة الأوراق، ربط الأسماء، حساب الدرجات.

مفصول عن app.py حتى يمكن اختباره آليًا دون Streamlit.
"""
import os
import re
import shutil
import tempfile
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd
from PIL import Image

import names as N
import omr
from common import letters, to_num, score_question

KCOLS = ["رقم السؤال", "الإجابة", "الدرجة", "المهارة"]
UNMATCHED = "— ورقة غير مربوطة بالكشف —"


# ---------------------------------------------------------------- ملفات مؤقتة
def new_tmp(tmpdirs: List[str]) -> str:
    d = tempfile.mkdtemp(prefix="sahma_")
    tmpdirs.append(d)
    return d


def cleanup(tmpdirs: List[str]) -> None:
    """يحذف كل الملفات المؤقتة (أوراق الطالبات وكشوف الأسماء) بعد انتهاء المعالجة."""
    for d in tmpdirs:
        shutil.rmtree(d, ignore_errors=True)
    tmpdirs.clear()


def save_upload(up, tmpdirs: List[str]) -> str:
    p = os.path.join(new_tmp(tmpdirs), re.sub(r"[^\w.\-]", "_", up.name) or "file")
    with open(p, "wb") as f:
        f.write(up.getbuffer())
    return p


def pdf_pages(path: str, tmpdirs: List[str], scale: float = 200 / 72) -> List[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    d = new_tmp(tmpdirs)
    out = []
    try:
        for i in range(len(pdf)):
            p = os.path.join(d, f"page{i + 1}.png")
            page = pdf[i]
            page.render(scale=scale).to_pil().save(p)
            page.close()
            out.append(p)
    finally:
        pdf.close()
    return out


# ---------------------------------------------------------------- الكشف ونموذج الإجابة
def uniquify(names: List[str]) -> Tuple[List[str], List[str]]:
    """يجعل الأسماء فريدة (لأن الدرجات تُخزَّن بالاسم). يرجع (الأسماء، المكررة الأصلية)."""
    seen: Dict[str, int] = {}
    out, dups = [], []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        if seen[n] == 1:
            out.append(n)
        else:
            if n not in dups:
                dups.append(n)
            out.append(f"{n} ({seen[n]})")
    return out, dups


def key_list(df: pd.DataFrame) -> List[Dict[str, object]]:
    key = []
    for _, r in df.iterrows():
        q = str(r.get("رقم السؤال", "") or "").translate(
            str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
        ).strip()
        if not q or q.lower() in ("nan", "none"):
            continue
        raw = str(r.get("الإجابة", "") or "").strip()
        essay = "مقال" in raw
        skill = str(r.get("المهارة", "") or "").strip()
        marks = to_num(r.get("الدرجة"), 1.0)
        key.append(
            dict(
                q=q,
                answer="" if essay else letters(raw),
                essay=essay,
                marks=marks if marks and marks > 0 else 1.0,
                skill="" if skill.lower() in ("nan", "none") else skill,
            )
        )
    return key


def key_problems(key: List[Dict[str, object]]) -> List[str]:
    """أخطاء في نموذج الإجابة تجعل التصحيح غير صحيح (يجب إصلاحها قبل البدء)."""
    problems = []
    if not key:
        return ["نموذج الإجابة فارغ."]
    seen, dup = set(), set()
    for k in key:
        (dup if k["q"] in seen else seen).add(k["q"])
    if dup:
        problems.append("أرقام أسئلة مكررة: " + "، ".join(sorted(dup)))
    missing = [str(k["q"]) for k in key if not k["essay"] and not k["answer"]]
    if missing:
        problems.append("أسئلة بلا إجابة صحيحة (A/B/C/D): " + "، ".join(missing))
    return problems


# ---------------------------------------------------------------- الأسماء من الورقة
def ocr_lines(strip_arr) -> List[str]:
    try:
        import pytesseract

        if strip_arr is None or getattr(strip_arr, "size", 0) == 0:
            return []
        im = Image.fromarray(strip_arr).convert("L")
        w, h = im.size
        im = im.resize((int(w * 1.8), int(h * 1.8)), Image.Resampling.LANCZOS)
        return pytesseract.image_to_string(im, lang="ara", config="--psm 6").splitlines()
    except Exception:
        return []


def detect_name(strip_arr, roster: List[str]) -> Tuple[Optional[str], str]:
    """يقرأ شريط الاسم ويطابقه مع الكشف. يرجع (الاسم المطابق أو None، النص المقروء)."""
    best_name, best_score, best_raw = None, 0.0, ""
    for line in ocr_lines(strip_arr):
        cand = N.clean_line(line)
        if not N.looks_like_name(cand):
            continue
        nm, score = N.match_name(cand, roster)
        if not best_raw:
            best_raw = cand
        if nm is not None and score >= 0.85 and score > best_score:  # خط اليد: لا ربط إلا بتطابق قوي جدًا
            best_name, best_score, best_raw = nm, score, cand
    return best_name, best_raw


# ---------------------------------------------------------------- نموذج المعلمة (الورقة الأولى)
def key_from_model_sheet(path: str, base_key: List[Dict[str, object]], rtl: bool = True):
    """يقرأ ورقة نموذج المعلمة (مظللة بالإجابات الصحيحة) ويملأ إجابات المفتاح منها.

    يرجع (مفتاح جديد، ملاحظات). الأسئلة التي لم تُقرأ بوضوح (فارغة/متعددة) تبقى بلا إجابة
    وتُذكر في الملاحظات؛ ولا يُكمل التصحيح حتى تُستكمل.
    """
    mcq = [k for k in base_key if not k["essay"]]
    notes: List[str] = []
    try:
        res = omr.read_sheet(omr.load_image(path), num_questions=max(len(mcq), 1), rtl=rtl)
    except Exception as ex:  # noqa: BLE001
        return base_key, [f"تعذرت قراءة نموذج المعلمة: {ex}"]
    ans = res.get("answers", [])
    if not ans:
        return base_key, ["تعذرت قراءة نموذج المعلمة (لم تُكتشف الدوائر)."]
    if res.get("rows", 0) and res["rows"] != len(mcq):
        notes.append(f"اكتُشف {res['rows']} صفًا في نموذج المعلمة والمفتاح فيه {len(mcq)} سؤالًا – تحققي من عدد الأسئلة")
    out = []
    j = 0
    for k in base_key:
        k2 = dict(k)
        if not k["essay"]:
            a = ans[j] if j < len(ans) else {"choice": "", "state": "blank"}
            j += 1
            if a["state"] == "ok":
                k2["answer"] = a["choice"]
            else:
                k2["answer"] = ""
                notes.append(f"س{k['q']}: لم تُقرأ إجابة النموذج بوضوح ({'تظليل متعدد' if a['state'] == 'multi' else 'فارغة'})")
        out.append(k2)
    return out, notes


def default_key(n: int) -> List[Dict[str, object]]:
    return [dict(q=str(i), answer="", essay=False, marks=1.0, skill="") for i in range(1, n + 1)]


def key_conflicts(key: List[Dict[str, object]], sheet_results: List[Dict]) -> List[str]:
    """يقارن عدد الأسئلة في المفتاح بما اكتُشف فعلًا في الأوراق (يكشف مفتاحًا لاختبار آخر)."""
    mcq = [k for k in key if not k["essay"]]
    rows = [r.get("rows", 0) for r in sheet_results if r.get("rows")]
    if not rows or not mcq:
        return []
    common = max(set(rows), key=rows.count)
    if common != len(mcq):
        return [f"أغلب الأوراق فيها {common} أسئلة بينما نموذج الإجابة فيه {len(mcq)} – قد يكون النموذج لاختبار آخر."]
    return []


# ---------------------------------------------------------------- قراءة الأسماء بـ Claude (اختياري)
def claude_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def claude_match_names(strips, roster: List[str]) -> List[Optional[str]]:
    """يرسل شريط الاسم المكتوب بخط اليد مع الكشف لنموذج Claude ويرجع الاسم المطابق (أو None).

    اختياري: يعمل فقط إن وُجد ANTHROPIC_API_KEY. لا يُخمَّن اسم خارج الكشف، وإن لم يتأكد يرجع None.
    """
    import base64
    import io
    import json

    import anthropic

    client = anthropic.Anthropic()
    model = os.environ.get("SAHMA_VISION_MODEL", "claude-opus-5-5")
    listing = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(roster))
    out: List[Optional[str]] = []
    for s in strips:
        if s is None:
            out.append(None)
            continue
        buf = io.BytesIO()
        Image.fromarray(s).convert("RGB").save(buf, "PNG")
        b64 = base64.standard_b64encode(buf.getvalue()).decode()
        try:
            msg = client.messages.create(
                model=model,
                max_tokens=200,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
                        {"type": "text", "text": (
                            "الصورة شريط اسم الطالبة من ورقة إجابة (قد يكون بخط اليد). "
                            "هذا كشف الأسماء:\n" + listing +
                            "\nأجب بـ JSON فقط: {\"index\": رقم الاسم المطابق في الكشف أو null إن لم تتأكد}. لا تخمّن."
                        )},
                    ],
                }],
            )
            txt = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            m = re.search(r"\{.*\}", txt, re.S)
            idx = json.loads(m.group(0)).get("index") if m else None
            out.append(roster[int(idx) - 1] if isinstance(idx, int) and 1 <= idx <= len(roster) else None)
        except Exception:  # noqa: BLE001
            out.append(None)
    return out


# ---------------------------------------------------------------- قراءة الأوراق
def _notes_for(res: Dict, mcq: List[Dict], name_note: str, has_essay: bool) -> List[str]:
    notes: List[str] = []
    if name_note:
        notes.append(name_note)
    ans = res.get("answers", [])
    if not ans:
        notes.append("تعذرت قراءة التظليل؛ أدخلي الإجابات يدويًا")
        return notes
    if res.get("rows", 0) and res["rows"] < len(mcq):
        notes.append(f"اكتُشف {res['rows']} صفًا فقط من {len(mcq)} – راجعي الأسئلة الناقصة")
    blank = [str(mcq[j]["q"]) for j, a in enumerate(ans[: len(mcq)]) if a["state"] == "blank"]
    multi = [str(mcq[j]["q"]) for j, a in enumerate(ans[: len(mcq)]) if a["state"] == "multi"]
    if len(ans) < len(mcq):
        blank += [str(k["q"]) for k in mcq[len(ans):]]
    if blank:
        notes.append("فارغة: س" + "، س".join(blank))
    if multi:
        notes.append("تظليل متعدد (يُحتسب خطأ): س" + "، س".join(multi))
    if has_essay:
        notes.append("أدخلي درجة المقالي")
    return notes


def read_papers(
    sheet_paths: List[str],
    key: List[Dict[str, object]],
    roster: List[str],
    rtl: bool = True,
    on_progress: Optional[Callable[[int, int], None]] = None,
    use_claude_names: bool = False,
    results_out: Optional[List[Dict]] = None,
) -> Tuple[pd.DataFrame, List]:
    mcq = [k for k in key if not k["essay"]]
    has_essay = any(k["essay"] for k in key)
    rows, strips = [], []
    n = len(sheet_paths)
    for i, path in enumerate(sheet_paths):
        if on_progress:
            on_progress(i, n)
        try:
            res = omr.read_sheet(omr.load_image(path), num_questions=max(len(mcq), 1), rtl=rtl)
        except Exception:
            res = {"ok": False, "answers": [], "name_strip": None}
        if results_out is not None:
            results_out.append({k: v for k, v in res.items() if k not in ("name_strip",)})

        strip = res.get("name_strip")
        if strip is None:
            try:
                im = Image.open(path).convert("RGB")
                strip = im.crop((0, 0, im.width, max(1, int(im.height * 0.25))))
                import numpy as np

                strip = np.asarray(strip)
            except Exception:
                strip = None

        cells: Dict[str, object] = {}
        ans = res.get("answers", [])
        for j, k in enumerate(mcq):
            cells[k["q"]] = ans[j]["choice"] if j < len(ans) else ""
        for k in key:
            if k["essay"]:
                cells[k["q"]] = float("nan")

        matched, raw = detect_name(strip, roster)
        if matched:
            name_note = ""
        elif raw:
            name_note = f"الاسم المقروء «{raw}» لا يطابق الكشف بوضوح – اختاري الاسم"
        else:
            name_note = "لم يُقرأ الاسم – اختاري الاسم من القائمة"

        notes = _notes_for(res, mcq, name_note, has_essay)
        rows.append(
            {
                "الورقة": i + 1,
                "الاسم": matched if matched else UNMATCHED,
                **{f"س{k['q']}": cells[k["q"]] for k in key},
                "ملاحظات": "؛ ".join(notes) if notes else "قُرئت بوضوح – راجعيها سريعًا قبل الاعتماد",
            }
        )
        strips.append(strip)
    if on_progress:
        on_progress(n, n)
    if use_claude_names and claude_available():
        todo = [i for i, r in enumerate(rows) if r["الاسم"] == UNMATCHED]
        got = claude_match_names([strips[i] for i in todo], roster)
        used = {r["الاسم"] for r in rows if r["الاسم"] != UNMATCHED}
        for i, nm in zip(todo, got):
            if nm and nm not in used:
                rows[i]["الاسم"] = nm
                used.add(nm)
                rows[i]["ملاحظات"] = "الاسم قُرئ بالذكاء الاصطناعي – تأكدي منه؛ " + rows[i]["ملاحظات"]
    return pd.DataFrame(rows), strips


# ---------------------------------------------------------------- الدرجات من جدول المراجعة
def scores_from_review(rev: pd.DataFrame, key, roster: List[str]):
    """يحسب الدرجات من جدول المراجعة (بعد تعديلات المعلمة).

    يرجع: scores, answers, unmatched(عدد الأوراق غير المربوطة), dups(أسماء اختيرت لأكثر من ورقة).
    لا تُحذف ورقة مكررة بصمت: تُرجع في dups ويمنع التطبيق إصدار التقرير حتى تُحل.
    """
    names_set = set(roster)
    scores: Dict[str, Dict[str, float]] = {}
    answers: Dict[str, Dict[str, object]] = {}
    unmatched, dups = 0, []
    for _, r in rev.iterrows():
        nm = str(r.get("الاسم") or "").strip()
        if not nm or nm == UNMATCHED or nm not in names_set:
            unmatched += 1
            continue
        if nm in scores:
            if nm not in dups:
                dups.append(nm)
            continue
        amap, smap = {}, {}
        for k in key:
            v = r.get(f"س{k['q']}", "")
            amap[k["q"]] = v
            smap[k["q"]] = score_question(k, v)
        scores[nm], answers[nm] = smap, amap
    return scores, answers, unmatched, dups
