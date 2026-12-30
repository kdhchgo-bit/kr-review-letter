"""scripts/verify_letter.py 회귀 테스트. 예문과 수치는 모두 가상이다.

실행: python -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_letter.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPT.parent))

import verify_letter as vl  # noqa: E402

NEW_KEYS = [
    "rt1_memo_hits", "rt2_colloquial_hits", "rt2_colloquial_warn_hits", "rt3_demand_hits",
    "rn1_dense_items", "rn2_key_numbers", "rn3_table_repeats",
]
OLD_KEYS = [
    "status", "exit_code", "change_rate_pct", "hb1_middle_dot_hits", "hb2_not_x_but_y_hits",
    "lt1_file_hits", "lt2_cell_hits", "lt3_crs_hits", "s1_hits", "warnings", "failures",
]


def check(text, before=""):
    return vl.verify_text(before, text)


def letter(*blocks, **top):
    return {"title": "관로 검토", "sections": [{"num": "1.0", "title": "검토 내용", "blocks": list(blocks)}], **top}


def check_letter(data):
    segments, tables = vl.letter_segments(data)
    return vl.verify_text("", "\n".join(s for _, s in segments), segments, tables)


def quantities(text):
    return [q["text"] for q in vl.find_quantities(text)]


class ToneCase(unittest.TestCase):
    def assert_hits(self, key, texts, status):
        for text in texts:
            with self.subTest(text=text):
                r = check(text)
                self.assertEqual(len(r[key]), 1, r[key])
                self.assertEqual(r["status"], status)

    def assert_clean(self, key, texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(check(text)[key], [])

    def test_rt1_hits_once_and_fails(self):
        self.assert_hits("rt1_memo_hits", [
            "관로 연장은 실측 아님", "표고는 추정치임", "표고는 추정값임.", "해당 구간은 대상 아님.", "표고 12 (추정치)",
            "대장과 매칭 완료", "미매칭 구간 정리", "도면과 대장 불일치", "시공 여유는 확인 필요", "추가 확인이 필요함",
            "현장 확인 요망", "추가 검토 필요", "추후 확인", "추후 재확인 필요", "재확인 필요", "재확인 후 반영",
            "미확인 관로", "자료 정합성 검토", "도면 정합 여부 검토", "심도 TBD", "TODO 단면 추가",
        ], "FAIL")

    def test_rt1_allows_lookalikes(self):
        self.assert_clean("rt1_memo_hits", [
            "도면과 대장이 일치함", "필요 폭을 확보함", "필요 수량을 산정함", "아님프 공법", "검토 필요성을 설명함",
            "현장에서 확인함", "부재 확인을 마침", "기존재확인", "매칭 펀드로 조달함", "TODOS 장비", "도면 기준",
            "통로 폭을 확인, 필요 폭을 적용",
        ])

    def test_rt2_fail(self):
        self.assert_hits("rt2_colloquial_hits", ["까보니 관이 있음", "까 봤더니 비어 있음", "뭐시기 밸브", "암튼 적정함"], "FAIL")

    def test_rt2_warn(self):
        self.assert_hits("rt2_colloquial_warn_hits", [
            "조사 안 한 구간", "조사를 안 함", "근거가 부족한 관로", "시공하기 어려움", "판단하기 어렵다",
            "선정한 이유는 다음과 같음", "선정이유", "주된 이유다.", "제외한 이유", "구간별로 나뉨", "자료가 없어서 제외함",
        ], "WARN")

    def test_rt2_allows_lookalikes(self):
        keys = ("rt2_colloquial_hits", "rt2_colloquial_warn_hits")
        for key in keys:
            self.assert_clean(key, [
                "이유식 제조시설", "추천안 한 가지를 제시함", "1안 한정 적용", "제안한 노선", "이 안 한 가지",
                "차이유무", "없어서는 안 될 시설", "선정 사유", "시공 곤란", "미실시 구간", "어려운 여건",
            ])

    def test_rt3(self):
        self.assert_hits("rt3_demand_hits", [
            "하나를 결정하여 회신 요청", "검토 후 회신 바람", "노선 결정 요청", "회신을 부탁드림", "회신하여 주시기 바랍니다",
        ], "WARN")
        self.assert_clean("rt3_demand_hits", ["회신 요청에 따라 검토함", "추천안과 추천 사유", "회신 내용을 반영함", "노선을 결정함"])

    def test_direct_quotes_are_excluded(self):
        r = check("관리기관은 “확인 필요, 암튼 회신 바람”으로 회신함\n기존 문서의 \"불일치\" 표기를 인용함")
        for key in NEW_KEYS[:4]:
            self.assertEqual(r[key], [])
        self.assertEqual(len(check("“대장”과 불일치, “도면” 기준")["rt1_memo_hits"]), 1)

    def test_hit_has_context(self):
        hit = check("경계부 시공 여유는 확인 필요")["rt1_memo_hits"][0]
        self.assertIn("확인 필요", hit)
        self.assertIn("시공 여유는", hit)

    def test_lines_are_not_joined(self):
        self.assertEqual(check("도면 확인\n필요 폭 산정")["rt1_memo_hits"], [])


class QuantityCase(unittest.TestCase):
    def test_counted(self):
        for text, expected in [
            ("연장 1.2 km, 폭 300m를 적용", ["1.2 km", "300m"]),
            ("전체의 26%와 사업비 12억 3,000만 원", ["26%", "12억 3,000만 원"]),
            ("유량 1,500 m³/일, 면적 200㎡", ["1,500 m³/일", "200㎡"]),
            ("심도 3~5 m, 폭 2 m ~ 4 m", ["3~5 m", "2 m ~ 4 m"]),
            ("통로 폭 600 mm, 관 상단 400 mm", ["600 mm", "400 mm"]),
            ("목표 30%", ["30%"]),
            ("강관 200 m, 5 m 관로", ["200 m", "5 m"]),
            ("강관은 600 mm 이격", ["600 mm"]),
            ("관경 300 mm, 연장 1.5 km", ["1.5 km"]),
            ("관로 3개소와 민원 5건", ["3개소", "5건"]),
        ]:
            with self.subTest(text=text):
                self.assertEqual(quantities(text), expected)

    def test_not_counted(self):
        for text in [
            "D150 관로", "D 150 mm", "300 mm 관", "300mm 강관으로 교체", "관경 200 mm", "관경은 150 mm에서 300 mm로 확대",
            "150 mm 및 300 mm 송수관로", "300 mm 덕타일 주철관", "관경 1.2 m", "내경 90 cm", "PE관 200 mm", "Ø300 mm", "2등급", "2030년 목표", "12쪽 참조",
            "제15조 제2항", "그림 3과 표 2", "표 1 건별 집계", "3원칙", "5건설사", "3배수지", "전체의 약 1/4", "지점 7", "“연장 5 km”",
        ]:
            with self.subTest(text=text):
                self.assertEqual(quantities(text), [])

    def test_same_value_in_other_unit(self):
        self.assertEqual(len(check("연장 1.2 km\n연장 1,200 m")["rn2_key_numbers"]), 1)


class NoiseCase(unittest.TestCase):
    TABLE = {
        "type": "table", "unit": "(단위: mm)", "header": ["구간", "관경(mm)", "폭", "비율(%)"],
        "rows": [["1", "150", "1,076", "11"], ["2", "200", "476", "22"], ["3", "300", "600", "33"]],
    }

    def warned(self, result, code):
        return any(w.startswith(code) for w in result["warnings"])

    def test_rn1_boundary(self):
        self.assertEqual(check("연장 1 km, 비율 20%")["rn1_dense_items"], [])
        r = check("연장 1 km, 비율 20%, 사업비 3억 원")
        self.assertEqual(len(r["rn1_dense_items"]), 1)
        self.assertIn("20%", r["rn1_dense_items"][0])
        self.assertEqual(r["exit_code"], 1)

    def test_rn2_boundary(self):
        lines = [f"비율 {n}%" for n in range(11, 17)]
        self.assertFalse(self.warned(check("\n".join(lines[:5] * 2)), "RN-2"))
        r = check("\n".join(lines))
        self.assertTrue(self.warned(r, "RN-2"))
        self.assertEqual(len(r["rn2_key_numbers"]), 6)

    def test_rn3_boundary(self):
        def run(*items):
            return check_letter(letter(self.TABLE, {"type": "bullets", "items": list(items)}))
        r = run("통로 폭 1,076 mm", "비율 22%", "비율 22%", "측구 폭 500 mm")
        self.assertEqual(len(r["rn3_table_repeats"]), 2)
        self.assertFalse(self.warned(r, "RN-3"))
        r = run("통로 폭 1,076 mm", "비율 22%", "측구 폭 0.476 m")
        self.assertEqual(len(r["rn3_table_repeats"]), 3)
        self.assertTrue(self.warned(r, "RN-3"))

    def test_rn3_needs_same_unit_and_skips_pipe_size(self):
        r = check_letter(letter(self.TABLE, {"type": "p", "text": "연장 11 m"}, {"type": "p", "text": "폭 150 mm"}))
        self.assertEqual(r["rn3_table_repeats"], [])

    def test_rn3_reads_rows_and_columns_grouped_by_grade_or_size(self):
        prose = {"type": "p", "text": "연장 110 m, 220 m, 330 m"}
        for first, column, labels in [
            ("등급", "연장(m)", ["1등급", "2등급", "3등급"]),
            ("연도", "연장(m)", ["2028년도", "2029년도", "2030년도"]),
            ("관경", "관경별 연장(m)", ["관경 150 mm", "관경 200 mm", "관경 300 mm"]),
            ("위치", "연장(m)", ["북쪽 옹벽", "남쪽 옹벽", "양쪽 여유"]),
        ]:
            table = {"type": "table", "header": [first, column], "rows": list(map(list, zip(labels, ["110", "220", "330"])))}
            with self.subTest(column=column, labels=labels):
                r = check_letter(letter(table, prose))
                self.assertEqual(len(r["rn3_table_repeats"]), 3)
                self.assertTrue(self.warned(r, "RN-3"))

    def test_rn3_skips_transposed_pipe_size_row(self):
        table = {"type": "table", "header": ["항목", "가", "나"], "rows": [["관경(mm)", "150", "200"], ["연장(m)", "110", "220"]]}
        r = check_letter(letter(table, {"type": "p", "text": "폭 150 mm, 연장 110 m"}))
        self.assertEqual(len(r["rn3_table_repeats"]), 1)

    def test_rn3_table_without_unit(self):
        table = {"type": "table", "header": ["항목", "연장"], "rows": [["가", "850"], ["나", "3"], ["다", "2030"]]}
        r = check_letter(letter(table, {"type": "p", "text": "연장 850 m, 3 m, 2,030 m"}))
        self.assertEqual(len(r["rn3_table_repeats"]), 1)

    def test_rn3_skipped_for_plain_text(self):
        self.assertEqual(check("| 폭 | 600 mm |\n폭 600 mm")["rn3_table_repeats"], [])

    def test_table_and_caption_do_not_count_as_narrative(self):
        table = {"type": "table", "header": ["항목", "값"], "rows": [["가", "1 m, 2 m, 3 m, 4 m, 5 m, 6 m"]], "note": "7 m, 8 m, 9 m"}
        r = check_letter(letter(table, {"type": "figure", "src": "figs/a.jpg", "caption": "그림 1. 1 m, 2 m, 3 m"}))
        self.assertEqual((r["rn1_dense_items"], r["rn2_key_numbers"]), ([], []))

    def test_headings_and_box_count(self):
        r = check_letter(letter(
            {"type": "h3", "text": "연장 1 m"}, {"type": "h4", "text": "연장 2 m"},
            {"type": "box", "title": "연장 3 m", "items": ["연장 4 m", "4 m, 5 m, 6 m"]},
        ))
        self.assertEqual(len(r["rn2_key_numbers"]), 6)
        self.assertEqual(len(r["rn1_dense_items"]), 1)


class LetterScopeCase(unittest.TestCase):
    def test_rt_covers_printed_text(self):
        table = {"type": "table", "header": ["불일치"], "rows": [["확인\n필요"]], "unit": "TBD", "note": "재확인"}
        data = letter(
            table, {"type": "figure", "src": "figs/a.jpg", "caption": "그림 1. 미매칭 구간"},
            {"type": "box", "title": "정합성", "items": ["TODO"]}, title="검토 필요",
        )
        data["sections"][0]["title"] = "추후 확인"
        self.assertEqual(len(check_letter(data)["rt1_memo_hits"]), 9)

    def test_rt_skips_src_and_internal_fields(self):
        data = letter(
            {"type": "figure", "src": "figs/불일치_확인 필요.jpg", "caption": "그림 1. 평면"},
            sources=["미확인 자료"], worklog=["확인 필요"], gis={"note": "정합성 TBD"},
        )
        self.assertEqual(check_letter(data)["rt1_memo_hits"], [])

    def test_adjacent_cells_are_not_joined(self):
        table = {"type": "table", "header": ["도면 확인", "필요 폭"], "rows": []}
        self.assertEqual(check_letter(letter(table))["rt1_memo_hits"], [])


class RegressionCase(unittest.TestCase):
    def test_hb_lt_hits(self):
        for text, key in [
            ("도면·대장 검토", "hb1_middle_dot_hits"),
            ("단순한 보수가 아닌 전면 교체", "hb2_not_x_but_y_hits"),
            ("평면도.dxf를 참조", "lt1_file_hits"),
            ("합계는 C57 참조", "lt2_cell_hits"),
            ("좌표계는 EPSG:5186", "lt3_crs_hits"),
        ]:
            with self.subTest(text=text):
                r = check(text)
                self.assertTrue(r[key])
                self.assertEqual((r["status"], r["exit_code"]), ("FAIL", 2))

    def test_clean_text_passes(self):
        r = check("그림 1의 통로 폭은 도면 기준으로 적정함")
        self.assertEqual((r["status"], r["exit_code"]), ("PASS", 0))
        self.assertEqual(set(r), set(OLD_KEYS + NEW_KEYS))

    def test_change_rate_and_mood(self):
        r = check("전혀 다른 내용", before="배관을 교체해야 한다")
        self.assertTrue(any(f.startswith("P0 ABORT") for f in r["failures"]))
        self.assertTrue(any("obligation" in w for w in r["warnings"]))

    def test_s1_warns(self):
        r = check("결론적으로 적정함")
        self.assertEqual((list(r["s1_hits"]), r["exit_code"]), (["ko_stock_closer"], 1))

    def test_lt2_allows_pipe_diameter(self):
        self.assertEqual(check("D150 이상 관로와 D300 관로를 조사함")["lt2_cell_hits"], [])
        for text in ("D57의 연장을 합산함", "C57의 연장을 합산함", "D50:D80의 연장을 합산함"):
            self.assertTrue(check(text)["lt2_cell_hits"], text)


class CliCase(unittest.TestCase):
    def run_cli(self, *args, encoding="utf-8"):
        env = dict(os.environ, PYTHONIOENCODING=encoding, PYTHONUTF8="0", PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, env=env, timeout=30)
        return p.returncode, p.stdout.decode(encoding), p.stderr

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_exit_codes(self):
        for text, code in [("적정함", 0), ("회신 바람", 1), ("확인 필요", 2)]:
            path = self.write("letter.json", json.dumps(letter({"type": "p", "text": text}), ensure_ascii=False))
            with self.subTest(text=text):
                rc, out, err = self.run_cli("--letter", path)
                self.assertEqual((rc, json.loads(out)["exit_code"]), (code, code), err)

    def test_after_overrides_letter(self):
        path = self.write("letter.json", json.dumps(letter({"type": "p", "text": "확인 필요"}), ensure_ascii=False))
        rc, out, _ = self.run_cli("--letter", path, "--after", self.write("after.txt", "적정함"))
        self.assertEqual((rc, json.loads(out)["rt1_memo_hits"]), (0, []))

    def test_cp949_stdout(self):
        path = self.write("after.txt", "➊ 구간 불일치")
        rc, out, err = self.run_cli("--after", path, encoding="cp949")
        self.assertEqual(rc, 2, err)
        self.assertIn("➊ 구간 불일치", json.loads(out)["rt1_memo_hits"][0])

    def test_figure_src_is_not_body_text(self):
        for caption, code in [("그림 1. 평면", 0), ("그림 1. 평면도.dxf", 2)]:
            data = letter({"type": "figure", "src": "figs/fig1.jpg", "caption": caption})
            path = self.write("letter.json", json.dumps(data, ensure_ascii=False))
            with self.subTest(caption=caption):
                rc, out, _ = self.run_cli("--letter", path)
                self.assertEqual((rc, bool(json.loads(out)["lt1_file_hits"])), (code, code == 2))

    def test_missing_input(self):
        self.assertEqual(self.run_cli()[0], 2)


if __name__ == "__main__":
    unittest.main()
