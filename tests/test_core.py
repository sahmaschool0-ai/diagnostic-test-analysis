"""اختبارات الأساس (بلا واجهة): الدرجات والتقرير ونموذج المعلمة. شغّلي: pytest -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pandas as pd

import pipeline as P
import report as R
from common import score_question

KEY = [dict(q=str(i + 1), answer=a, essay=False, marks=1.0, skill=f"مهارة {i + 1}") for i, a in enumerate("BACBCACBAD")]


def test_score_and_report_tables_only_tested():
    names = ["أ", "ب", "ج"]
    ans = {"أ": "BACBCACBAD", "ب": "AAAAAAAAAA"}
    scores = {n: {k["q"]: score_question(k, ans[n][i]) for i, k in enumerate(KEY)} for n in ans}
    st = R.compute(names, KEY, scores, {})
    assert len(st["T"]) == 2 and st["absent_names"] == ["ج"]
    meta = dict(gender="F", stage="ابتدائي", grade="خامس", subject="إنجليزي", ttype="تقويمي", sem="الأول", year="١٤٤٨هـ")
    h = R._html(meta, st, ["إجراء"], 8.0, 1.0)
    assert "غائبة" not in h and "<svg" in h


def test_key_problems_flags_missing_answers():
    assert P.key_problems(P.default_key(5))


def test_key_conflicts():
    assert P.key_conflicts(KEY, [{"rows": 5}, {"rows": 5}, {"rows": 5}])
    assert not P.key_conflicts(KEY, [{"rows": 10}])


def test_weak_name_ocr_not_linked(monkeypatch):
    monkeypatch.setattr(P, "ocr_lines", lambda strip: ["نوره محمد العنزي"])
    nm, _ = P.detect_name(object(), ["نوره مشعل الشمري", "نوره محمد الشمري"])
    assert nm is None


def test_paste_names():
    import names as N
    assert N.from_text("الجوري سامي الشمري\nتالا علي الحميد\n") == ["الجوري سامي الشمري", "تالا علي الحميد"]


def test_paste_names_slash_and_lines():
    import names as N
    got = N.from_text("الجوري سامي الشمري / تالا علي الحميد/ترف عمر الرشيدي\nجود حزام الانسي")
    assert got == ["الجوري سامي الشمري", "تالا علي الحميد", "ترف عمر الرشيدي", "جود حزام الانسي"]


def test_vision_provider_and_names(monkeypatch):
    import vision
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert vision.provider() is None and vision.ask_json(b"x", "q") == {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert vision.provider() == "claude"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert vision.provider() == "gemini"
    monkeypatch.setattr(vision, "ask_json", lambda img, prompt, mime="image/png": {"index": 2})
    import numpy as np
    assert P.claude_match_names([np.zeros((10, 10, 3), dtype="uint8"), None], ["أ ب ج", "د هـ و"]) == ["د هـ و", None]


def test_clean_skill_keeps_english_colon_and_strips_label():
    import keyparse as K
    assert K.clean_skill("Future: will") == "Future: will"
    assert K.clean_skill("المهارة: الماضي البسيط") == "الماضي البسيط"


def test_excel_roundtrip(tmp_path):
    import io
    from openpyxl import load_workbook
    import xlsx_io as X
    key = [dict(q="1", answer="B", essay=False, marks=1.0, skill="س"), dict(q="2", answer="", essay=True, marks=2.0, skill="ص")]
    names = ["أ ب ج", "د هـ و", "ز ح ط"]
    wb = load_workbook(io.BytesIO(X.build_template(names, key)))
    ws = wb[X.SHEET]
    ws.cell(X.R_FIRST, 4, "b"); ws.cell(X.R_FIRST, 5, 1.5)          # حاضرة: إجابة وحرف صغير ودرجة
    ws.cell(X.R_FIRST + 1, 3, 0)                                    # غائبة
    ws.cell(X.R_FIRST + 2, 4, "ب")                                  # حرف عربي
    buf = io.BytesIO(); wb.save(buf)
    res = X.parse_filled(buf.getvalue())
    assert not res["errors"] and res["names"] == names and len(res["rows"]) == 2
    assert res["rows"][0]["answers"] == {"1": "B", "2": 1.5}
    assert res["rows"][1]["answers"]["1"] == "B"
    assert res["key"][1]["answer"] == "مقالي" and res["key"][1]["marks"] == 2.0


def test_excel_bad_layout():
    import io
    from openpyxl import Workbook
    import xlsx_io as X
    b = io.BytesIO(); Workbook().save(b)
    assert X.parse_filled(b.getvalue())["errors"]
