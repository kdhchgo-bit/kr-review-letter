"""scripts/check_layout.py 시험. 가상 HTML과 PDF만 쓴다.

실행: python tests/test_check_layout.py
HTML 시험은 playwright와 브라우저가 없으면 건너뛴다.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_layout.py"
spec = importlib.util.spec_from_file_location("check_layout", SCRIPT)
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)

try:
    pymupdf = cl.import_pymupdf()
except cl.LayoutError:
    pymupdf = None


def browser_ready():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            cl.launch(p).close()
        return True
    except Exception:
        return False


HTML_OK = pymupdf is not None and browser_ready()

SHEET_CSS = """<!doctype html><meta charset="utf-8"><style>@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0}
.a4-sheet{width:210mm;height:297mm;padding:15mm;position:relative;overflow:hidden;display:flex;flex-direction:column}
.a4-body{flex:1;min-height:0}.wrap{height:100%}.b{border:1px solid #000}
.a4-footer{position:absolute;top:287mm;left:0;right:0;text-align:center;font-size:9pt}</style>"""
FLOW_CSS = """<!doctype html><meta charset="utf-8"><style>@page{size:A4;margin:17mm 15mm}@page cover{margin:0}*{box-sizing:border-box}
body{margin:0;font-size:11pt}main{max-width:180mm;margin:auto}.b{border:1px solid #000}
.cover{page:cover;width:210mm;height:297mm;padding:60mm 25mm;break-after:page}</style>"""


def sheet(height, n=1, extra=""):
    """본문 상자 하단이 15+height mm에 오는 쪽. 쪽 번호 상단은 287mm다."""
    foot = f'<div class="a4-footer">- {n} -</div>' if n else ""
    return (f'<section class="a4-sheet"><div class="a4-body"><div class="wrap">'
            f'<div class="b" style="height:{height}mm">본문</div>{extra}</div></div>{foot}</section>')


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_check(self, src, *opts):
        args = cl.parse_args([str(src), "--out", str(self.dir / "png"), "--dpi", "96", *opts])
        return cl.check(src.resolve(), args)

    def html(self, text, *opts):
        src = self.dir / "가상 레터.html"
        src.write_text(text, encoding="utf-8")
        return self.run_check(src, *opts)

    def statuses(self, result):
        return [m["status"] for m in result["pages"]]


@unittest.skipUnless(HTML_OK, "playwright, 브라우저, PyMuPDF 필요")
class SheetTest(Base):
    def test_gap_and_exemptions(self):
        # 검은 테두리 상자 하단이 262, 215, 270 mm -> 빈 공간 25 초과/정상/마지막 쪽 예외
        r = self.html(SHEET_CSS + sheet(257) + sheet(200, 2) + sheet(270, 3) + sheet(50, 4))
        self.assertEqual(r["mode"], "sheet")
        self.assertEqual(self.statuses(r), ["PASS", "WARN", "WARN", "PASS"])
        for m, want in zip(r["pages"], (15, 72, 2, 222)):
            self.assertAlmostEqual(m["gap_mm"], want, delta=0.3)
        self.assertEqual(r["pages"][-1]["exempt"], "마지막 쪽")
        self.assertEqual(r["exit_code"], 1)

    def test_overflow_fails_even_on_last_page(self):
        r = self.html(SHEET_CSS + sheet(257) + sheet(275, 2))
        self.assertEqual(self.statuses(r), ["PASS", "FAIL"])
        self.assertIn("쪽 번호 침범", r["pages"][1]["fail"][0])
        r = self.html(SHEET_CSS + sheet(257) + sheet(300, 2))
        self.assertIn("종이 아래로 넘침", r["pages"][1]["fail"][0])
        self.assertEqual(r["exit_code"], 2)

    def test_grown_sheet_fails(self):
        css = SHEET_CSS.replace("height:297mm;padding", "min-height:297mm;padding").replace("top:287mm", "bottom:6mm")
        r = self.html(css + sheet(320))
        self.assertIn("용지보다", " ".join(r["pages"][0]["fail"]))

    def test_cover_modes(self):
        body = SHEET_CSS + sheet(100, 0) + sheet(257) + sheet(257, 2)
        self.assertEqual(self.html(body)["pages"][0]["exempt"], "표지")
        self.assertEqual(self.html(body, "--cover", "none")["exit_code"], 1)
        body = SHEET_CSS + '<header class="cover" style="width:210mm;height:297mm">제목</header>' + sheet(257) + sheet(257, 2)
        r = self.html(body)
        self.assertEqual(len(r["pages"]), 3)
        self.assertEqual((r["pages"][0]["exempt"], r["exit_code"]), ("표지", 0))

    def test_clip_wide_broken(self):
        clip = '<div style="height:5mm;overflow:hidden"><p style="margin:0;height:40mm">가<br>나<br>다<br>라</p></div>'
        wide = '<div class="b" style="width:250mm;height:2mm"></div>'
        img = '<img src="none.png" alt="그림">'
        r = self.html(SHEET_CSS + sheet(200, 1, clip) + sheet(250, 2, wide) + sheet(240, 3, img))
        notes = [" ".join(m["fail"]) for m in r["pages"]]
        self.assertIn("상자에서 잘림", notes[0])
        self.assertIn("종이 오른쪽 넘침", notes[1])
        self.assertIn("깨진 이미지 1개", notes[2])

    def test_png_is_print_size_and_stale_removed(self):
        (self.dir / "png").mkdir()
        for name in ("page09.png", "page_mine.png"):
            (self.dir / "png" / name).write_bytes(b"x")
        r = self.html(SHEET_CSS + sheet(257))
        pix = pymupdf.Pixmap(r["pages"][0]["png"])
        self.assertAlmostEqual(pix.width / pix.xres * 25.4, 210, delta=0.6)
        self.assertAlmostEqual(pix.height / pix.yres * 25.4, 297, delta=0.6)
        self.assertEqual(sorted(p.name for p in (self.dir / "png").iterdir()), ["page01.png", "page_mine.png"])


@unittest.skipUnless(HTML_OK, "playwright, 브라우저, PyMuPDF 필요")
class FlowTest(Base):
    COVER = '<header class="cover">제목</header>'

    def test_pages(self):
        blocks = "".join(f'<div class="b" style="height:{h}mm;break-after:page">본문</div>' for h in (255, 150))
        r = self.html(FLOW_CSS + self.COVER + f"<main>{blocks}<p>끝</p></main>")
        self.assertEqual(r["mode"], "flow")
        self.assertEqual(self.statuses(r), ["PASS", "PASS", "WARN", "PASS"])
        self.assertEqual([m["exempt"] for m in r["pages"]], ["표지", "", "", "마지막 쪽"])
        self.assertAlmostEqual(r["pages"][1]["gap_mm"], 15, delta=0.6)  # 297 - 10 - (17 + 255)
        self.assertAlmostEqual(r["pages"][2]["gap_mm"], 120, delta=0.6)

    def test_wide_and_tall_and_broken(self):
        r = self.html(FLOW_CSS + self.COVER + '<main><div class="b" style="width:220mm">넓은 표</div></main>')
        self.assertIn("본문 폭 넘침 40", r["document_failures"][0])
        self.assertEqual(r["exit_code"], 2)
        r = self.html(FLOW_CSS + '<main><svg width="50mm" height="400mm" style="display:block"></svg><img src="none.png"></main>')
        text = " ".join(r["document_failures"])
        self.assertIn("그림 높이 400mm", text)
        self.assertIn("깨진 이미지 1개", text)


@unittest.skipUnless(pymupdf, "PyMuPDF 필요")
class PdfTest(Base):
    def pdf(self, pages, *opts, tint=False):
        """pages: (내용 하단 mm 또는 None, 쪽 번호 글자 또는 None)"""
        doc = pymupdf.open()
        for bottom, number in pages:
            page = doc.new_page(width=210 / cl.PT, height=297 / cl.PT)
            if tint:
                page.draw_rect(page.rect, color=None, fill=(0.9, 0.95, 1))
            if bottom:
                page.draw_rect(pymupdf.Rect(50, 50, 500, bottom / cl.PT), color=None, fill=(0, 0, 0.6))
            if number:
                page.insert_text((290, 290 / cl.PT), number, fontsize=10)
        src = self.dir / "출력본.pdf"
        doc.save(src)
        return self.run_check(src, *opts)

    def test_numbered(self):
        r = self.pdf([(100, None), (270, "- 1 -"), (200, "- 2 -"), (288, "- 3 -"), (100, "- 4 -")])
        self.assertEqual(self.statuses(r), ["PASS", "PASS", "WARN", "FAIL", "PASS"])
        self.assertEqual(r["pages"][0]["exempt"], "표지")
        self.assertEqual(r["pages"][1]["baseline"], "page-number")
        self.assertAlmostEqual(r["pages"][1]["gap_mm"], 16, delta=1.5)
        self.assertIn("쪽 번호 침범", r["pages"][3]["fail"][0])

    def test_body_text_over_number_fails(self):
        for number in ("- {} -", "{}"):
            doc = pymupdf.open()
            for n in (1, 2, 3):
                page = doc.new_page(width=210 / cl.PT, height=297 / cl.PT)
                page.insert_text((290, 278 / cl.PT), number.format(n), fontsize=10)
                page.insert_text((60, (265 if n == 1 else 278) / cl.PT), "body text", fontsize=10)
            src = self.dir / "침범.pdf"
            doc.save(src)
            r = self.run_check(src)
            self.assertEqual([m["baseline"] for m in r["pages"]], ["page-number"] * 3)
            self.assertEqual(self.statuses(r), ["PASS", "FAIL", "FAIL"])

    def test_table_digits_are_not_page_number(self):
        doc = pymupdf.open()
        for value in ("120", "85", "-7"):
            doc.new_page(width=210 / cl.PT, height=297 / cl.PT).insert_text((400, 272 / cl.PT), value, fontsize=10)
        src = self.dir / "표.pdf"
        doc.save(src)
        self.assertEqual([m["baseline"] for m in self.run_check(src)["pages"]], ["assumed"] * 3)

    def test_unnumbered_uses_baseline(self):
        r = self.pdf([(270, None), (270, None)])
        self.assertEqual((r["pages"][0]["exempt"], r["pages"][0]["baseline"]), ("", "assumed"))
        self.assertAlmostEqual(r["pages"][0]["gap_mm"], 17, delta=0.5)
        r = self.pdf([(270, None), (270, None)], "--baseline-mm", "24")
        self.assertEqual(r["exit_code"], 1)

    def test_thresholds_blank_tint(self):
        pages = [(240, "1"), (270, "2")]
        self.assertEqual(self.pdf(pages)["exit_code"], 1)
        self.assertEqual(self.pdf(pages, "--max-mm", "60")["exit_code"], 0)
        self.assertEqual(self.pdf(pages, "--max-mm", "60", tint=True)["exit_code"], 0)
        r = self.pdf([(270, "1"), (None, "2")])  # 빈 쪽은 마지막 쪽이어도 알린다
        self.assertEqual(r["pages"][1]["warn"], ["빈 쪽"])

    def test_text_outside_paper(self):
        doc = pymupdf.open()
        doc.new_page().insert_text((560, 300), "outside the paper edge", fontsize=11)
        src = self.dir / "a.pdf"
        doc.save(src)
        self.assertIn("종이 밖 글자", self.run_check(src)["pages"][0]["fail"][0])


class CliTest(Base):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)], capture_output=True)

    def test_errors_are_exit_3(self):
        bad = self.dir / "깨진.pdf"
        bad.write_bytes(b"not a pdf")
        txt = self.dir / "a.txt"
        txt.write_text("x", encoding="utf-8")
        for args in ([self.dir / "없음.html"], [txt], [bad], [], [bad, "--min-mm", "30"], [bad, "--content-mm", "x"]):
            p = self.cli(*args)
            self.assertEqual(p.returncode, 3, args)
            self.assertIn("오류", p.stderr.decode("utf-8"))

    @unittest.skipUnless(pymupdf, "PyMuPDF 필요")
    def test_json_and_text(self):
        doc = pymupdf.open()
        doc.new_page().draw_rect(pymupdf.Rect(50, 50, 500, 780), fill=(0, 0, 0))
        src = self.dir / "한글 출력.pdf"
        doc.save(src)
        p = self.cli(src, "--json", "-")
        data = json.loads(p.stdout.decode("utf-8"))
        self.assertEqual((p.returncode, data["status"], len(data["pages"])), (0, "PASS", 1))
        self.assertTrue((self.dir / "한글 출력_pages" / "page01.png").is_file())
        p = self.cli(src, "--json", self.dir / "r.json")
        lines = p.stdout.decode("utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("PASS page01"))
        self.assertEqual(json.loads((self.dir / "r.json").read_text(encoding="utf-8")), data)


if __name__ == "__main__":
    unittest.main()
