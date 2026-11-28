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
