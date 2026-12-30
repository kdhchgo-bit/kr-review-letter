#!/usr/bin/env python3
"""레터 HTML 또는 PDF의 쪽마다 넘침과 아래쪽 빈 공간을 재고 인쇄 크기 PNG를 저장한다.

사용:
  python -I scripts/check_layout.py <레터.html>
  python -I scripts/check_layout.py <한글출력본.pdf> --out <PNG폴더> --json result.json
  python -I scripts/check_layout.py <build.py 한글출력본.pdf> --cover first
    (build.py의 한글본은 표지에도 쪽 번호가 찍혀 자동으로 표지를 가릴 수 없다)

빈 공간은 마지막 내용의 하단부터 쪽 번호 상단까지의 거리(mm)다. 쪽 번호가 없는 쪽은
종이 하단에서 --baseline-mm(기본 10) 위를 쪽 번호 자리로 본다.

판정과 종료 코드:
  PASS 0  모든 쪽 정상
  WARN 1  빈 공간이 --min-mm ~ --max-mm(기본 5~25) 밖, 빈 쪽, 여백 침범
  FAIL 2  쪽 번호나 종이 끝을 넘음, 상자에서 잘림, 폭 넘침, 깨진 이미지
  오류 3  입력 없음, 라이브러리나 브라우저 없음 등 측정 불가
표지와 마지막 쪽은 빈 공간 기준만 면제하고 넘침은 똑같이 검사한다.

측정 방식:
  sheet  .a4-sheet 고정 쪽 상자가 있는 HTML. 브라우저 배치 좌표로 잰다.
  flow   .cover와 main으로 흐르는 HTML(build.py, assets/letter.html). PDF로 인쇄해 잰다.
  pdf    PDF 직접 입력. 쪽을 그림으로 그려 마지막 내용이 있는 행을 찾는다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PX = 25.4 / 96  # CSS px -> mm
PT = 25.4 / 72  # PDF pt -> mm
TOL = 0.1       # 쪽 번호 침범 허용 오차(mm)
EDGE_TOL = 0.5  # 종이 끝, 여백, 상자 잘림 허용 오차(mm)
NUMBER_ZONE = 30  # PDF에서 쪽 번호를 찾는 종이 하단 범위(mm)
PAGE_NO = re.compile(r"(\d{1,4})(?:\s*/\s*\d{1,4})?\s*쪽?|[-–—]\s*\d{1,4}\s*[-–—]")


class LayoutError(Exception):
    """측정 자체가 불가능한 경우. 종료 코드 3."""


# 글자, 그림, 선이나 바탕이 보이는 상자만 내용으로 센다. 투명한 래퍼를 세면 flex:1 상자 때문에
# 빈 공간이 0으로 나온다. 조상 상자의 overflow에 가려진 양은 cut으로 따로 돌려준다.
MEASURE = """(root, footSel) => {
  const box = root.getBoundingClientRect(), st = getComputedStyle(root);
  const foot = footSel ? root.querySelector(footSel) : null;
  const o = {bottom: null, right: null, what: '', wideWhat: '', cut: 0, cutWhat: '', tall: 0, broken: 0};
  const media = new Set(['img', 'svg', 'canvas', 'video', 'object', 'iframe']);
  const label = t => (t || '').replace(/\\s+/g, ' ').trim().slice(0, 30);
  const add = (b, clip, name) => {
    if (b.width <= 1 || b.height <= 1) return;
    if (o.bottom === null || b.bottom > o.bottom) { o.bottom = b.bottom; o.what = name; }
    if (o.right === null || b.right > o.right) { o.right = b.right; o.wideWhat = name; }
    const cut = Math.max(b.bottom - clip.bottom, b.right - clip.right);
    if (cut > o.cut) { o.cut = cut; o.cutWhat = name; }
  };
  const seen = c => c && c !== 'transparent' && !/^rgba\\(.*,\\s*0\\)$|\\/\\s*0\\)$/.test(c);
  const visible = (cs, b) => {
    // 고정 쪽과 같은 크기로 깐 배경은 내용이 아니다.
    if (footSel && Math.abs(b.width - box.width) < 2 && Math.abs(b.height - box.height) < 2) return false;
    if (seen(cs.backgroundColor) && cs.backgroundColor !== 'rgb(255, 255, 255)') return true;
    if (cs.backgroundImage !== 'none') return true;
    return ['Top', 'Right', 'Bottom', 'Left'].some(s =>
      parseFloat(cs['border' + s + 'Width']) > 0 && cs['border' + s + 'Style'] !== 'none' && seen(cs['border' + s + 'Color']));
  };
  const walk = (n, clip) => {
    for (const c of n.childNodes) {
      if (c.nodeType === 3) {
        if (!c.textContent.trim() || getComputedStyle(n).visibility === 'hidden') continue;
        const g = document.createRange(); g.selectNodeContents(c);
        for (const b of g.getClientRects()) add(b, clip, label(c.textContent));
      } else if (c.nodeType === 1 && c !== foot) {
        const cs = getComputedStyle(c), tag = c.tagName.toLowerCase();
        if (cs.display === 'none' || cs.position === 'fixed') continue;
        const b = c.getBoundingClientRect(), shown = cs.visibility !== 'hidden';
        const name = '<' + tag + '> ' + label(c.textContent || c.getAttribute('alt'));
        if (media.has(tag)) {
          if (shown) { add(b, clip, name); o.tall = Math.max(o.tall, b.height); }
          if (tag === 'img' && !(c.complete && c.naturalWidth)) o.broken++;
          continue;
        }
        if (cs.display !== 'contents' && shown && visible(cs, b)) add(b, clip, name);
        // 화면낭독용으로 1px 상자에 숨긴 글자는 내용으로 보지 않는다.
        if (cs.overflowY !== 'visible' && b.width <= 1 && b.height <= 1) continue;
        walk(c, {bottom: cs.overflowY === 'visible' ? clip.bottom : Math.min(clip.bottom, b.bottom),
                 right: cs.overflowX === 'visible' ? clip.right : Math.min(clip.right, b.right)});
      }
    }
  };
  walk(root, {bottom: Infinity, right: Infinity});
  const f = foot && foot.getBoundingClientRect();
  return Object.assign(o, {
    id: root.id, boxTop: box.top, boxBottom: box.bottom, boxLeft: box.left, boxRight: box.right,
    padRight: box.right - parseFloat(st.paddingRight),
    footTop: f && f.height ? f.top : null, foot: foot ? label(foot.textContent) : '',
    cover: root.matches('.cover') || !!root.querySelector('.cover, .cover-band-wrap, .cover-maintitle')
  });
}"""

READY = """async () => {
  for (const i of document.images) i.loading = 'eager';
  const wait = Promise.all([document.fonts.ready, ...[...document.images].map(i => i.decode().catch(() => {}))]);
  await Promise.race([wait, new Promise(r => setTimeout(r, 10000))]);
}"""


def import_pymupdf():
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError as e:
            raise LayoutError("PyMuPDF가 없습니다. pip install pymupdf") from e
    return pymupdf


def new_page(label="", number=""):
    """쪽 하나의 측정 결과. gap_mm은 쪽 번호 상단까지, edge_mm은 종이 끝까지 남은 거리."""
    return {"label": label, "number": number, "cover": False, "blank": False, "gap_mm": None,
            "edge_mm": None, "baseline": "page-number" if number else "assumed", "last_item": "",
            "fail": [], "warn": [], "png": None}


# ---------------------------------------------------------------- PDF

def ink_extent(pix, skip):
    """회색 픽스맵에서 바탕색과 다른 마지막 행 번호를 찾는다. skip 영역(px)은 무시한다."""
    w, h, stride = pix.width, pix.height, pix.stride
    data = bytearray(pix.samples)
    bg = data[(h - 3) * stride + 2]  # 왼쪽 아래 모서리를 종이 바탕으로 본다
    blank = bytes(v for v in range(256) if abs(v - bg) <= 6)
    for x0, y0, x1, y1 in skip:
        x0, x1 = max(0, x0), min(w, x1)
        for y in range(max(0, y0), min(h, y1)):
            data[y * stride + x0:y * stride + x1] = bytes([bg]) * max(0, x1 - x0)
    # 종이 치수를 px로 올림한 가장자리는 바탕색이 섞이므로 2px씩 뺀다.
    for y in range(h - 3, -1, -1):
        if data[y * stride + 2:y * stride + w - 2].translate(None, blank):
            return y
    return None


def text_lines(page):
    """(화면 방향 상자, 글자) 목록. INFINITE_RECT를 줘야 종이 밖 글자까지 나온다."""
    pymupdf = import_pymupdf()
    lines = []
    for block in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE,
                               clip=pymupdf.INFINITE_RECT())["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                lines.append((pymupdf.Rect(line["bbox"]) * page.rotation_matrix, text))
    return lines


def find_numbers(texts, papers):
    """쪽마다 쪽 번호 줄을 찾는다. 없으면 None.

    "- 3 -"은 바로 인정한다. 숫자만 있는 줄은 표의 숫자일 수 있어, 다른 쪽의 같은 높이에
    쪽 순서대로 이어지는 숫자가 있을 때만 인정한다. 한 쪽짜리는 맨 아래에 홀로 있으면 인정한다.
    """
    cands = []
    for i, (lines, paper) in enumerate(zip(texts, papers)):
        for line in lines:
            up = (paper.height - line[0].y0) * PT  # 종이 하단에서 줄 상단까지
            m = PAGE_NO.fullmatch(line[1])
            if m and 0 < up < NUMBER_ZONE:
                cands.append((i, up, int(m[1]) - i if m[1] else None, line))
    found = [None] * len(texts)
    for i, up, offset, line in cands:
        if offset is None:
            ok = True
        elif len(texts) == 1:
            ok = sum(r.y1 > line[0].y0 for r, _ in texts[0]) == 1
        else:
            ok = any(j != i and o == offset and abs(u - up) < 1 for j, u, o, _ in cands)
        if ok and (found[i] is None or line[0].y1 > found[i][0].y1):
            found[i] = line
    return found


def measure_pdf(doc, out, dpi, baseline_mm, numbered=True):
    pymupdf = import_pymupdf()
    pages = []
    texts = [text_lines(page) for page in doc]
    numbers = find_numbers(texts, [page.rect for page in doc]) if numbered else [None] * len(texts)
    for i, page in enumerate(doc):
        paper, lines, number = page.rect, texts[i], numbers[i]
        inside = [x for x in lines if x[0].y0 < paper.y1 and x[0].x0 < paper.x1]
        m = new_page(number=number[1] if number else "")

        pix = page.get_pixmap(dpi=dpi)
        m["png"] = str(out / f"page{i + 1:02d}.png")
        pix.save(m["png"])
        skip = []
        if number:
            z = dpi / 72
            r = number[0]
            skip.append((int(r.x0 * z) - 2, int(r.y0 * z) - 1, int(r.x1 * z) + 3, int(r.y1 * z) + 2))
        last = ink_extent(page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY), skip)
        if last is None:
            m["blank"] = True
        else:
            bottom = (last + 1) * 25.4 / dpi
            height = paper.height * PT
            base = number[0].y0 * PT if number else height - baseline_mm
            m["gap_mm"], m["edge_mm"] = base - bottom, height - bottom
            body = [x for x in inside if x is not number]
            if body:
                m["last_item"] = max(body, key=lambda x: x[0].y1)[1][:30]
        over = [(max(r.y1 - paper.y1, r.x1 - paper.x1) * PT, t) for r, t in lines]
        worst = max(over, default=(0, ""))
        if worst[0] > EDGE_TOL:
            m["fail"].append(f"종이 밖 글자 {worst[0]:.1f}mm ({worst[1][:30]})")
        # 잘라 넣은 그림은 원본 크기 상자가 종이를 벗어날 수 있어 WARN으로만 알린다.
        img = max((max(b[3] - paper.y1, b[2] - paper.x1) * PT for b in
                   (pymupdf.Rect(x["bbox"]) * page.rotation_matrix for x in page.get_image_info())), default=0)
        if img > EDGE_TOL:
            m["warn"].append(f"그림 상자가 종이를 {img:.1f}mm 벗어남")
        pages.append(m)
    return pages


# ---------------------------------------------------------------- HTML

def launch(p):
    errors = []
    for channel in ("msedge", "chrome", None):
        try:
            return p.chromium.launch(channel=channel) if channel else p.chromium.launch()
        except Exception as e:  # playwright는 채널이 없을 때도 일반 Error를 낸다
            errors.append(str(e).splitlines()[0])
    raise LayoutError("브라우저를 열 수 없습니다(Edge, Chrome, Chromium): " + " / ".join(errors))


def measure_sheets(page, sheets, count, args, out):
    pymupdf = import_pymupdf()
    pages = []
    for i in range(count):
        el = sheets.nth(i)
        r = el.evaluate(MEASURE, args.footer)
        m = new_page(r["id"], r["foot"] if r["footTop"] is not None else "")
        m["cover"] = r["cover"]
        pix = pymupdf.Pixmap(el.screenshot())
        pix.set_dpi(args.dpi, args.dpi)
        m["png"] = str(out / f"page{i + 1:02d}.png")
        pix.save(m["png"])
        if r["bottom"] is None:
            m["blank"] = True
        else:
            base = r["footTop"] if m["number"] else r["boxBottom"] - args.baseline_mm / PX
            m["gap_mm"] = (base - r["bottom"]) * PX
            m["edge_mm"] = (r["boxBottom"] - r["bottom"]) * PX
            m["last_item"] = r["what"]
            wide = (r["right"] - r["padRight"]) * PX
            if r["right"] - r["boxRight"] > EDGE_TOL / PX:
                m["fail"].append(f"종이 오른쪽 넘침 {(r['right'] - r['boxRight']) * PX:.1f}mm ({r['wideWhat']})")
            elif wide > EDGE_TOL and not m["cover"]:
                m["warn"].append(f"오른쪽 여백 침범 {wide:.1f}mm ({r['wideWhat']})")
        # min-height 쪽은 넘치면 쪽 번호까지 함께 내려가므로 상자 높이로 잡는다.
        paper_h = 210 if r["boxRight"] - r["boxLeft"] > 250 / PX else 297
        grown = (r["boxBottom"] - r["boxTop"]) * PX - paper_h
        if grown > EDGE_TOL:
            m["fail"].append(f"쪽 상자가 용지보다 {grown:.1f}mm 김")
        add_common(m["fail"], r)
        pages.append(m)
    return pages


def add_common(fail, r):
    if r["cut"] * PX > 1:  # 줄 높이보다 큰 글꼴 상자 때문에 생기는 1mm 이하 차이는 무시
        fail.append(f"상자에서 잘림 {r['cut'] * PX:.1f}mm ({r['cutWhat']})")
    if r["broken"]:
        fail.append(f"깨진 이미지 {r['broken']}개")


def measure_flow(page, args, out):
    """흐름형. 쪽을 특정할 수 없는 폭 넘침, 잘림, 깨진 이미지는 문서 단위로 돌려준다."""
    pymupdf = import_pymupdf()
    width, height = args.content_mm
    page.set_viewport_size({"width": round(width / PX), "height": 1000})
    doc_fail = []
    has_cover = page.locator(".cover").count() > 0
    main = page.locator("main")
    for el in [page.locator(".cover").first] * has_cover + [main.first if main.count() else page.locator("body")]:
        r = el.evaluate(MEASURE, None)
        wide = 0 if r["right"] is None else (r["right"] - r["boxRight"]) * PX
        if wide > EDGE_TOL and not (has_cover and r["cover"]):
            doc_fail.append(f"본문 폭 넘침 {wide:.1f}mm, 인쇄할 때 문서 전체가 축소됨 ({r['wideWhat']})")
        if r["tall"] * PX > height + EDGE_TOL and not r["cover"]:
            doc_fail.append(f"그림 높이 {r['tall'] * PX:.0f}mm가 본문 높이 {height:.0f}mm보다 큼")
        add_common(doc_fail, r)
    pdf = page.pdf(prefer_css_page_size=True, print_background=True, format="A4")
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        # letter.css에는 쪽 번호가 없으므로 본문 끝의 숫자를 쪽 번호로 오인하지 않게 찾지 않는다.
        pages = measure_pdf(doc, out, args.dpi, args.baseline_mm, numbered=False)
    if has_cover and pages:
        pages[0]["cover"] = True
    return pages, doc_fail


def measure_html(src, args, out):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as e:
        raise LayoutError("playwright가 없습니다. pip install playwright") from e
    with sync_playwright() as p:
        browser = launch(p)
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 1200}, device_scale_factor=args.dpi / 96)
            page.emulate_media(media="print")
            page.goto(src.as_uri(), wait_until="load", timeout=30000)
            page.evaluate(READY)
            sheets = page.locator(args.sheet)
            if sheets.count():
                # 고정 쪽과 함께 쓴 .cover도 쪽으로 센다(서로 포함 관계인 것은 제외).
                both = page.locator(f"{args.sheet}, .cover:not(:is({args.sheet}) .cover):not(:has({args.sheet}))")
                return "sheet", measure_sheets(page, both, both.count(), args, out), []
            pages, doc_fail = measure_flow(page, args, out)
            return "flow", pages, doc_fail
        except Error as e:
            raise LayoutError("HTML 측정 실패: " + str(e).splitlines()[0]) from e
        finally:
            browser.close()


# ---------------------------------------------------------------- 판정

def judge(pages, args):
    """쪽마다 status, exempt, fail, warn을 확정한다."""
    if args.cover == "first" and pages:
        pages[0]["cover"] = True
    elif args.cover == "none":
        for m in pages:
            m["cover"] = False
    elif len(pages) > 1 and not pages[0]["number"] and any(m["number"] for m in pages[1:]):
        pages[0]["cover"] = True  # 뒤쪽에만 쪽 번호가 있으면 첫 쪽은 표지
    for i, m in enumerate(pages):
        m["page"] = i + 1
        m["exempt"] = "표지" if m["cover"] else "마지막 쪽" if i == len(pages) - 1 else ""
        gap = m["gap_mm"]
        if m["blank"]:
            m["warn"].append("빈 쪽")
        elif m["edge_mm"] < -TOL:
            m["fail"].insert(0, f"종이 아래로 넘침 {-m['edge_mm']:.1f}mm ({m['last_item']})")
        elif m["number"] and gap < -TOL:
            m["fail"].insert(0, f"쪽 번호 침범 {-gap:.1f}mm ({m['last_item']})")
        elif not m["exempt"] and gap < args.min_mm:
            m["warn"].insert(0, f"빈 공간 부족(기준 {args.min_mm:g}mm 이상)")
        elif not m["exempt"] and gap > args.max_mm:
            m["warn"].insert(0, f"빈 공간 초과(기준 {args.max_mm:g}mm 이하)")
        m["status"] = "FAIL" if m["fail"] else "WARN" if m["warn"] else "PASS"
        for k in ("gap_mm", "edge_mm"):
            m[k] = None if m[k] is None else round(m[k], 1)


def check(src, args):
    if not src.is_file():
        raise LayoutError(f"파일이 없습니다: {src}")
    kind = src.suffix.lower()
    if kind not in (".html", ".htm", ".pdf"):
        raise LayoutError(f"HTML 또는 PDF만 지원합니다: {src.name}")
    pymupdf = import_pymupdf()
    out = (args.out or src.with_name(src.stem + "_pages")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("page*.png"):  # 쪽수가 줄었을 때 이전 결과가 섞이지 않게 한다
        if re.fullmatch(r"page\d{2,}\.png", old.name):
            old.unlink()
    doc_fail = []
    if kind == ".pdf":
        mode = "pdf"
        try:
            doc = pymupdf.open(src)
        except Exception as e:
            raise LayoutError(f"PDF를 열 수 없습니다: {e}") from e
        with doc:
            if doc.needs_pass:
                raise LayoutError("암호가 걸린 PDF입니다.")
            pages = measure_pdf(doc, out, args.dpi, args.baseline_mm)
    else:
        mode, pages, doc_fail = measure_html(src, args, out)
    if not pages:
        raise LayoutError("측정할 쪽이 없습니다.")
    judge(pages, args)
    states = {m["status"] for m in pages} | ({"FAIL"} if doc_fail else set())
    status = "FAIL" if "FAIL" in states else "WARN" if "WARN" in states else "PASS"
    return {"status": status, "exit_code": {"PASS": 0, "WARN": 1, "FAIL": 2}[status], "source": str(src),
            "mode": mode, "min_mm": args.min_mm, "max_mm": args.max_mm, "baseline_mm": args.baseline_mm,
            "png_dir": str(out), "document_failures": doc_fail, "pages": pages}


def report(result):
    rows = []
    for m in result["pages"]:
        gap = "   -  " if m["gap_mm"] is None else f"{m['gap_mm']:6.1f}"
        notes = m["fail"] + m["warn"] + ([f"{m['exempt']} 예외"] if m["exempt"] else [])
        name = " ".join(x for x in (m["label"], m["number"] or "번호 없음") if x)
        rows.append(f"{m['status']} page{m['page']:02d} 빈 공간 {gap}mm  [{name}]  {' / '.join(notes)}".rstrip())
    rows += [f"FAIL 문서 전체  {x}" for x in result["document_failures"]]
    n = {s: sum(m["status"] == s for m in result["pages"]) for s in ("PASS", "WARN", "FAIL")}
    rows.append(f"{result['status']}: {len(result['pages'])}쪽 (PASS {n['PASS']}, WARN {n['WARN']}, FAIL {n['FAIL']}), "
                f"방식 {result['mode']}, PNG {result['png_dir']}")
    return "\n".join(rows)


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse 기본값 2는 FAIL과 겹친다
        self.print_usage(sys.stderr)
        self.exit(3, f"오류: {message}\n")


def size_mm(text):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)[xX](\d+(?:\.\d+)?)", text)
    if not m or not all(float(v) > 0 for v in m.groups()):
        raise argparse.ArgumentTypeError("180x263 형식으로 씁니다")
    return float(m[1]), float(m[2])


def parse_args(argv=None):
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, help="HTML 또는 PDF")
    ap.add_argument("--out", type=Path, help="PNG 폴더 (기본: 원본 옆 <이름>_pages)")
    ap.add_argument("--json", metavar="PATH", help="JSON 저장 경로. -를 주면 표준 출력에 JSON만 낸다")
    ap.add_argument("--min-mm", type=float, default=5, help="빈 공간 하한 (기본 5)")
    ap.add_argument("--max-mm", type=float, default=25, help="빈 공간 상한 (기본 25)")
    ap.add_argument("--baseline-mm", type=float, default=10,
                    help="쪽 번호가 없을 때 종이 하단에서 쪽 번호 자리까지의 거리 (기본 10)")
    ap.add_argument("--cover", choices=("auto", "first", "none"), default="auto",
                    help="표지 판별. auto는 표지 클래스가 있거나 첫 쪽에만 쪽 번호가 없을 때 표지로 본다")
    ap.add_argument("--dpi", type=int, default=150, help="PNG 해상도 (기본 150)")
    ap.add_argument("--sheet", default=".a4-sheet", help="고정 쪽 상자 선택자")
    ap.add_argument("--footer", default=".a4-footer", help="쪽 번호 선택자")
    ap.add_argument("--content-mm", type=size_mm, default=(180.0, 263.0), metavar="폭x높이",
                    help="흐름형 HTML의 본문 영역 (기본 180x263, letter.css의 @page 여백 기준)")
    args = ap.parse_args(argv)
    if args.min_mm > args.max_mm:
        ap.error("--min-mm이 --max-mm보다 큽니다")
    if not 36 <= args.dpi <= 600:
        ap.error("--dpi는 36~600입니다")
    return args


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # cp949 환경에서 못 쓰는 글자 때문에 멈추지 않게 한다
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    try:
        result = check(args.source.resolve(), args)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.json and args.json != "-":
            Path(args.json).write_text(text, encoding="utf-8")
        print(text if args.json == "-" else report(result))
        return result["exit_code"]
    except (LayoutError, OSError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # 처리하지 못한 예외의 기본 종료 코드 1이 WARN과 섞이지 않게 한다
        print(f"오류: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(3)
