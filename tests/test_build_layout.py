"""HWPX 행 높이와 쪽 배분 검사. 한글 프로그램 없이 XML과 추정값만 본다."""
import json
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build as B  # noqa: E402

warnings.simplefilter("ignore", DeprecationWarning)
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
LONG = "가상 구간의 토피와 지장물 위치를 함께 검토하여 굴착 폭을 줄이는 방안을 적용함"


def table(n, **kw):
    return {"type": "table", "unit": "(단위: m)", "header": ["번호", "검토 내용", "연장"], "align": ["c", "l", "r"],
            "widths": [10, 40, 20], "rows": [[str(i + 1), LONG if i % 2 else "표준", "10.0"] for i in range(n)], **kw}


def letter(*sections):
    return {"title": "가상 검토", "sections": [
        {"num": f"{i + 1}.0", "title": "검토", "blocks": list(b)} for i, b in enumerate(sections)]}


class BuildLayout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, size in {"wide": (800, 400), "square": (600, 600)}.items():
            Image.new("RGB", size, "#eef4fb").save(self.dir / f"{name}.jpg")

    def build(self, L):
        out = self.dir / "o.hwpx"
        before, after = B.render_hwpx(L, self.dir, out)
        with zipfile.ZipFile(out) as z:
            root = ET.fromstring(z.read("Contents/section0.xml"))
        return root, before, after

    def tables(self, root):
        """표지 표를 뺀 표 목록"""
        return list(root.iter(HP + "tbl"))[1:]

    def test_row_heights(self):
        root, _, _ = self.build(letter([table(4)]))
        for t in self.tables(root):
            total = 0
            for tr in t.findall(HP + "tr"):
                hs = {int(c.find(HP + "cellSz").get("height")) for c in tr.findall(HP + "tc")}
                self.assertEqual(len(hs), 1)
                h = hs.pop()
                total += h
                self.assertGreaterEqual(h / B.MM, 11 * B.PT + 2 * B.CELL_Y - 0.01)
                self.assertTrue(all(c.get("hasMargin") == "1" for c in tr.findall(HP + "tc")))
            self.assertEqual(int(t.find(HP + "sz").get("height")), total)
        data = self.tables(root)[1].findall(HP + "tr")
        one, many = (int(r.find(HP + "tc").find(HP + "cellSz").get("height")) for r in data[1:3])
        self.assertGreater(many, one)  # 여러 줄이 들어가는 행이 더 높다

    def test_line_count(self):
        self.assertEqual(B.line_count("표준", 50), 1)
        self.assertGreaterEqual(B.line_count(LONG, 50), 3)
        self.assertGreater(B.line_count("가" * 40, 50), 1)  # 띄어쓰기 없는 긴 어절

    def test_growth_stays_on_page(self):
        L = letter([table(5)], [{"type": "figure", "src": "wide.jpg", "caption": "그림 1. 가상"}, table(7, note="주) 가상")],
                   [{"type": "figure", "src": "square.jpg", "caption": "그림 2. 가상"}, {"type": "p", "text": LONG}], [table(3)])
        _, before, after = self.build(L)
        self.assertEqual(len(before), len(after))
        for b, a in zip(before, after):
            self.assertLessEqual(a, b + 1e-6)
            self.assertGreaterEqual(a, min(b, B.RESERVE) - 1e-6)
        self.assertLess(sum(after[:-1]), sum(before[:-1]))

    def test_long_table_splits_between_rows(self):
        root, _, _ = self.build(letter([table(40)], [table(3)]))
        data = [t for t in self.tables(root) if int(t.get("rowCnt")) > 1]
        self.assertEqual(data[0].find(HP + "pos").get("treatAsChar"), "0")
        self.assertEqual(data[0].get("pageBreak"), "TABLE")
        self.assertEqual(data[0].get("repeatHeader"), "1")
        self.assertEqual(data[1].find(HP + "pos").get("treatAsChar"), "1")

    def test_unit_row_stays_with_split_table(self):
        for n in range(20, 36):
            L = letter([{"type": "p", "text": "가상 문단임."}] * n + [table(40)])
            atoms = B.body_atoms(B.Hw(), L, self.dir)
            B.fill_pages(atoms)
            unit, tbl = atoms[-2:]
            self.assertEqual(unit.page, tbl.page)
            top = sum(a.h for a in atoms[:-2])
            left = B.BODY_H - top
            if unit.h - 2 < left < unit.h + sum(tbl.rows[:3]):
                self.assertTrue(unit.page_break, f"문단 {n}개, 잔여 {left:.1f} mm")

    def test_tall_box_can_break(self):
        root, _, _ = self.build(letter([{"type": "box", "title": "의견", "items": [LONG] * 45}]))
        box = self.tables(root)[-1]
        self.assertEqual(box.find(HP + "pos").get("treatAsChar"), "0")
        self.assertEqual(box.get("pageBreak"), "CELL")

    def test_sample_builds(self):
        src = ROOT / "examples/sample"
        L = json.loads((src / "letter.json").read_text(encoding="utf-8"))
        before, after = B.render_hwpx(L, src, self.dir / "s.hwpx")
        self.assertTrue(all(a > -5 for a in after))


if __name__ == "__main__":
    unittest.main()
