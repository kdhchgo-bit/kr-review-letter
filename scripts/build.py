"""검토 레터 렌더러: letter.json -> HTML(단일 파일) + HWPX + QGZ + 삽도 JPG

사용: python -I scripts/build.py <원고폴더> <출력폴더>
원고폴더에는 letter.json, figs/, gis/ 가 있다. 스키마는 references/letter-schema.md.
"""
import base64, html, io, json, math, os, re, sys, uuid, zipfile
from pathlib import Path
from PIL import Image, ImageFont

REPO = Path(__file__).resolve().parent.parent
CSS = (REPO / "assets/letter.css").read_text(encoding="utf-8")
# 표지 값은 letter.json의 project / agency / ci 로 받는다 (main에서 설정)
CI = None
PROJECT = ""
AGENCY = ""
FONT = "Noto Serif KR"
import datetime as _dt
DEFAULT_DATE = f"{_dt.date.today().year}년 {_dt.date.today().month}월"
HWP_FONT_400 = "Noto Serif KR HWP 400"  # 한글은 가변(VF) 글꼴을 못 써서 정적 굵기 글꼴을 연결한다
HWP_FONT_800 = "Noto Serif KR HWP 800"
FONT_CSS = '@font-face{font-family:"Noto Serif KR";src:local("Noto Serif KR"),local("NotoSerifKR");}'


def b64(path, maxw=None):
    im = Image.open(path)
    fmt = "PNG" if path.suffix.lower() == ".png" else "JPEG"
    if maxw and im.width > maxw:
        im = im.resize((maxw, round(im.height * maxw / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    if fmt == "JPEG":
        im.convert("RGB").save(buf, "JPEG", quality=88)
    else:
        im.save(buf, "PNG")
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


def esc(s):
    return html.escape(str(s if s is not None else "")).replace("\n", "<br>")


# ---------------------------------------------------------------- HTML
def render_html(L, src):
    out = []
    a = out.append
    a('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
      '<meta name="viewport" content="width=device-width,initial-scale=1">'
      f'<title>{esc(L["title"])}</title><style>{FONT_CSS}{CSS}'
      '.box-title{font-weight:800;margin:0 0 1mm}.box-solid ul,.box-alert ul{margin:0}'
      '.tbl-note{font-size:11pt;margin:1mm 0 0 0}'
      '@media screen{body{background:#e9edf2}.cover,main{background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.15)}'
      '.cover{margin:8mm auto}main{padding:12mm 15mm;margin:8mm auto;max-width:210mm}}'
      '</style></head><body>')
    a('<header class="cover"><div class="cover-band-wrap"><div class="cover-bar-1"></div><div class="cover-bar-2"></div>'
      '<div class="cover-bar-3"></div><div class="cover-title-box">'
      f'<p class="cover-project">{esc(PROJECT)}</p><h1 class="cover-maintitle">{esc(L["title"])}</h1></div>'
      '<div class="cover-bar-3"></div><div class="cover-bar-2"></div><div class="cover-bar-1"></div></div>'
      f'<time class="cover-date">{esc(L.get("date") or DEFAULT_DATE)}</time>'
      f'<div class="cover-agency">' + (f'<img class="cover-agency-symbol" src="{b64(CI)}" alt="{esc(AGENCY)} 심벌">' if CI else '') +
      f'<span class="cover-agency-name">{AGENCY}</span></div></header><main>')
    for s in L["sections"]:
        a(f'<h2 class="sec-banner"><span class="sec-num">{esc(s["num"])}</span>'
          f'<span class="sec-title-bar">{esc(s["title"])}</span><span class="sec-cap"></span></h2>')
        for b in s.get("blocks", []):
            t = b.get("type")
            if t == "h3":
                a(f'<h3>{esc(b["text"])}</h3>')
            elif t == "h4":
                a(f'<h4>{esc(b["text"])}</h4>')
            elif t == "p":
                a(f'<p>{esc(b["text"])}</p>')
            elif t == "bullets":
                a('<ul>' + "".join(f'<li>{esc(i)}</li>' for i in b["items"]) + '</ul>')
            elif t == "box":
                cls = "box-alert" if b.get("style") == "alert" else "box-solid"
                a(f'<div class="{cls}">' + (f'<p class="box-title">{esc(b["title"])}</p>' if b.get("title") else "")
                  + '<ul class="tbl-bullet-list">' + "".join(f'<li>{esc(i)}</li>' for i in b.get("items", [])) + '</ul></div>')
            elif t == "table":
                if b.get("unit"):
                    a(f'<p class="table-unit">{esc(b["unit"])}</p>')
                hdr = b["header"]
                n = len(hdr)
                al = (b.get("align") or ["c"] * n) + ["c"] * n
                w = b.get("widths")
                a('<table class="rep-table">')
                if w:
                    a('<colgroup>' + "".join(f'<col style="width:{x}%">' for x in w) + '</colgroup>')
                a('<thead><tr>' + "".join(f'<th>{esc(h)}</th>' for h in hdr) + '</tr></thead><tbody>')
                rc = b.get("row_class") or []
                for i, r in enumerate(b["rows"]):
                    c = rc[i] if i < len(rc) else None
                    cls = {"total": ' class="total-row"', "highlight": ' class="highlight-row"'}.get(c, "")
                    tds = []
                    for j, v in enumerate(r):
                        k = {"c": "c", "r": "r"}.get(al[j], "")
                        tds.append(f'<td{" class=%s" % chr(34) + k + chr(34) if k else ""}>{esc(v)}</td>')
                    a(f'<tr{cls}>' + "".join(tds) + '</tr>')
                a('</tbody></table>')
                if b.get("note"):
                    a(f'<p class="tbl-note">{esc(b["note"])}</p>')
            elif t == "figure":
                p = src / b["src"]
                if p.exists():
                    a(f'<figure><img src="{b64(p, 2000)}" alt="{esc(b.get("caption", ""))}">'
                      f'<figcaption>{esc(b.get("caption", ""))}</figcaption></figure>')
    a('</main></body></html>')
    return "".join(out)


# ---------------------------------------------------------------- HWPX
MM = 7200 / 25.4  # HWPUNIT per mm


PT = 25.4 / 72  # mm per pt
CW = 180  # 본문 폭 mm
BODY_H = 254.0  # 본문 높이 mm = 297 - 위아래 여백 15*2 - 머리말 5 - 꼬리말 8
RESERVE = 7.0  # 늘린 뒤에도 쪽 아래에 남겨 두는 높이 (추정 오차 흡수)
TAIL_MIN = 80.0  # 마지막 쪽 내용이 이보다 적으면 앞쪽 그림을 줄여 합쳐 본다
VOID_MAX = 25.0  # 이보다 많이 비면 다음 표를 나눠 당겨 온다
ROW_GROW = 8.0  # 표 본문 행 하나를 늘리는 상한 mm
HEAD_GROW = 4.0  # 머리행, 의견 상자를 늘리는 상한 mm
FIG_H = 150.0  # 그림 기본 최대 높이 mm
FIG_SHRINK = 0.12  # 조금 모자라 다음 쪽으로 밀릴 때 그림을 줄이는 상한 비율
FIG_H_MAX = 200.0  # 남는 높이로 키울 때의 최대 높이 mm
CELL_X, CELL_Y = 1.7, 1.8  # 표 셀 안쪽 여백 mm (좌우, 위아래)
BOX_X, BOX_Y = 3.0, 2.4  # 의견 상자 안쪽 여백 mm
TBL_LS, LIST_LS = 150, 180  # 셀 줄간격, 불렛 줄간격 %
LAST_LINE = 0.625  # 쪽 끝 줄은 줄간격 없이 글자 높이만 들어가면 된다 (줄간격 160% 기준)
_FONTS = {}


def text_w(text, size, bold=False):
    """한글 출력 기준 글자 폭 합 mm. 공백은 한글처럼 반각으로 본다."""
    if bold not in _FONTS:
        _FONTS[bold] = None
        name = f"NotoSerifKR-HWP{800 if bold else 400}-Regular.ttf"
        for base in (os.environ.get("WINDIR", "C:/Windows") + "/Fonts",
                     os.environ.get("LOCALAPPDATA", "") + "/Microsoft/Windows/Fonts"):
            try:
                _FONTS[bold] = ImageFont.truetype(os.path.join(base, name), 1000)
                break
            except OSError:
                pass
    f = _FONTS[bold]
    em = 0.0
    for ch in text:
        if ch == " ":
            em += 0.5
        elif f:
            em += f.getlength(ch) / 1000
        else:
            em += 0.65 if ord(ch) < 0x2000 else 1.0
    return em * size * PT


def line_count(text, width, size=11, bold=False):
    """어절 단위로 줄을 나눴을 때의 줄 수. 폭을 2% 줄여 조금 넉넉히 센다."""
    width = max(width * 0.98, size * PT)
    n, x = 1, 0.0
    for word in str(text).split(" "):
        w = text_w(word, size, bold)
        if x and x + size * PT / 2 + w > width:
            n, x = n + 1, 0.0
        elif x:
            x += size * PT / 2
        x += w
        while x > width:  # 한 줄보다 긴 어절
            n, x = n + 1, x - width
    return n


def cell_height(lines, width, size=11, bold=False, ls=TBL_LS, pad=CELL_Y):
    """셀 내용이 들어가는 최소 높이 mm. 마지막 줄 아래의 줄간격은 한글이 넣지 않는다."""
    n = sum(line_count(t, width, size, bold) for t in lines)
    return size * PT * ((n - 1) * ls / 100 + 1) + 2 * pad


class Atom:
    """쪽 계산 단위. lead: 앞뒤 간격, rows: 행(또는 줄) 높이, caps: 행마다 늘릴 수 있는 상한"""

    def __init__(self, kind, rows, emit, lead=0.0, caps=None, keep=False, fig=None):
        self.kind, self.rows, self.emit, self.lead = kind, rows, emit, lead
        self.caps = caps or [0.0] * len(rows)
        self.keep = keep  # 다음 요소와 같은 쪽
        self.fig = fig  # 그림 높이 (현재, 최대)
        self.split = False  # 쪽을 넘어 나뉘는 표
        self.page_break = False
        self.page = 0

    @property
    def h(self):
        return self.lead + sum(self.rows)


def spill_two_rows(a, room):
    """나뉘는 표의 마지막 한 행만 다음 쪽에 남지 않게, 앞 행을 조금 키워 두 행을 넘긴다."""
    head, two = sum(a.rows[:-2]), a.rows[-2]
    if head < room < sum(a.rows) + two:
        add = max(room - head - two / 2, 0.0) / (len(a.rows) - 2)
        a.rows = [r + add for r in a.rows[:-2]] + a.rows[-2:]


def paginate(atoms):
    """최소 높이로 쪽을 나눠 (쪽별 사용 높이, 표가 이어지는 쪽, 쪽별 추가 여유)를 돌려준다. atom.page, split, page_break를 채운다."""
    used, page = [0.0], []
    split_pages = set()  # 표가 다음 쪽으로 이어져 이미 끝까지 찬 쪽
    loose = {}  # 나뉜 표가 끝나는 쪽: 한 행쯤 어긋날 수 있어 여유를 더 둔다

    def grow_room():
        return sum(sum(a.caps) + (a.fig[1] - a.fig[0] if a.fig else 0) for a in page if not a.split)

    def new_page():
        used.append(0.0)
        page.clear()

    def put(a):
        used[-1] += a.h
        a.page = len(used) - 1
        page.append(a)

    i = 0
    while i < len(atoms):
        j = i
        while atoms[j].keep and j + 1 < len(atoms):
            j += 1
        group, last = atoms[i:j + 1], atoms[j]
        i = j + 1
        # core: 묶음에서 자리를 정하는 요소. 표 뒤에 묶인 주석은 tail로 둔다
        c = next((k for k, a in enumerate(group) if a.kind == "table"), len(group) - 1)
        lead_atoms, core, tail = group[:c], group[c], group[c + 1:]
        head = sum(a.h for a in lead_atoms)
        if core.kind == "para":  # 문단은 줄 단위로 쪽을 넘는다
            if used[-1] and used[-1] + head + core.lead + core.rows[0] * LAST_LINE > BODY_H:
                new_page()
            for a in lead_atoms:
                put(a)
            core.page = len(used) - 1
            used[-1] += core.lead
            for r in core.rows:
                if used[-1] + r * LAST_LINE > BODY_H:
                    new_page()
                used[-1] += r
            continue
        need = head + core.h + sum(a.h for a in tail)
        room = BODY_H - used[-1]
        # 조금 모자라면 이 쪽 그림을 줄여 함께 담는다
        figs = [a for a in page + group if a.fig]
        give = sum(a.fig[0] * FIG_SHRINK for a in figs)
        short_tail = need + sum(a.h for a in atoms[i:]) < TAIL_MIN  # 거의 빈 마지막 쪽이 생기는 경우
        if 0 < need - room <= give - 1 and (short_tail or room - grow_room() > VOID_MAX):
            lack = min(need - room + 5, give)
            for a in figs:
                cut = lack * a.fig[0] * FIG_SHRINK / give
                a.fig = (a.fig[0] - cut, a.fig[0] - cut)
                a.rows[0] -= cut
                if a in page:
                    used[-1] -= cut
            head = sum(a.h for a in lead_atoms)
            need = head + core.h + sum(a.h for a in tail)
            room = BODY_H - used[-1]
        if need > room and core.kind != "figure":
            is_table = core.kind == "table"
            first = head + core.lead + sum(core.rows[:3])  # 머리행과 두 행
            pull = is_table and len(core.rows) >= 6 and first <= room and room - grow_room() > VOID_MAX
            if pull or need > BODY_H:
                if first > room and used[-1]:
                    # 제목, 단위 행, 머리행만 쪽 끝에 남는 것을 막는다
                    group[0].page_break = room > min(12.0, head) - 2
                    new_page()
                core.split = True
                for a in lead_atoms:
                    put(a)
                core.page = len(used) - 1
                used[-1] += core.lead
                if is_table:
                    spill_two_rows(core, BODY_H - used[-1])
                rows = core.rows if is_table else [5.0] * math.ceil(sum(core.rows) / 5)
                for k, r in enumerate(rows):
                    if used[-1] + r > BODY_H:
                        new_page()
                        split_pages.add(len(used) - 2)
                        used[-1] += rows[0] if is_table and k else 0  # 반복 머리행
                    used[-1] += r
                loose[len(used) - 1] = min(max(rows), 15.0)
                for a in tail:
                    if used[-1] + a.lead + sum(a.rows) * LAST_LINE > BODY_H:
                        new_page()
                    put(a)
                continue
        if need > room and used[-1]:
            new_page()
        for a in group:
            put(a)
    return used, split_pages, loose


def fill_pages(atoms):
    """쪽마다 남는 높이를 그림, 표 행 순서로 나눠 준다. (쪽별 최소 여백, 늘린 뒤 여백)을 돌려준다."""
    used, split_pages, loose = paginate(atoms)
    before = [BODY_H - u for u in used]
    after, ratios = [], []
    for n, room in enumerate(before):
        spare = max(room - RESERVE - loose.get(n, 0.0), 0.0)
        last_page = n == len(before) - 1
        # 쪽을 넘어 나뉘는 표가 걸친 쪽은 끝 위치가 바뀌지 않게 늘리지 않는다
        items = [a for a in atoms if a.page == n and not a.split]
        if n in split_pages:
            spare = 0.0
        for a in items:
            if a.fig and not last_page:
                g = min(spare, a.fig[1] - a.fig[0])
                a.fig = (a.fig[0] + g, a.fig[1])
                a.rows[0] += g
                spare -= g
                room -= g
        total = sum(sum(a.caps) for a in items)
        f = min(1.0, spare / total) if total else 0.0
        if last_page:  # 마지막 쪽은 앞쪽 표와 비슷한 행 높이까지만
            f = min(f, sum(ratios) / len(ratios) if ratios else 0.5)
        elif total:
            ratios.append(f)
        for a in items:
            a.rows = [r + f * c for r, c in zip(a.rows, a.caps)]
        after.append(room - f * total)
    return before, after


class Hw:
    def __init__(self):
        from hwpx import HwpxDocument
        self.doc = HwpxDocument.new()
        self.d = self.doc
        self.pcache = {}
        self.ccache = {}
        self.bcache = {}
        self.d.set_page_size(width=round(210 * MM), height=round(297 * MM))
        self.d.set_page_margins(left=round(15 * MM), right=round(15 * MM), top=round(15 * MM),
                                bottom=round(15 * MM), header=round(5 * MM), footer=round(8 * MM))

    def cs(self, size=11, bold=False, color=None):
        k = (size, bold, color)
        if k not in self.ccache:
            self.ccache[k] = self.d.ensure_run_style(size=size, bold=bold, color=color or "#111111")
        return self.ccache[k]

    def ps(self, **fmt):
        k = tuple(sorted(fmt.items()))
        if k not in self.pcache:
            p = self.d.add_paragraph("", inherit_style=False)
            idx = len(self.d.paragraphs) - 1
            self.d.set_paragraph_format(paragraph_index=idx, **fmt)
            self.pcache[k] = self.d.paragraphs[idx].para_pr_id_ref
            p.remove()
        return self.pcache[k]

    def bf(self, color="#000000", fill=None, width="0.12 mm", borders=None):
        k = (color, fill, width, tuple(borders) if borders else None)
        if k not in self.bcache:
            kw = dict(border_color=color, border_width=width)
            if fill:
                kw["fill_color"] = fill
            if borders is not None:
                kw["active_borders"] = borders
            self.bcache[k] = self.d.ensure_border_fill(**kw)
        return self.bcache[k]

    def para(self, text, size=11, bold=False, color=None, **fmt):
        fmt.setdefault("line_spacing_percent", 160)
        return self.d.add_paragraph(text, para_pr_id_ref=self.ps(**fmt), char_pr_id_ref=self.cs(size, bold, color),
                                    inherit_style=False)

    def cell_para(self, cell, text, size=11, bold=False, color=None, first=True, **fmt):
        fmt.setdefault("line_spacing_percent", 150)
        pid, cid = self.ps(**fmt), self.cs(size, bold, color)
        if first and cell.paragraphs:
            p = cell.paragraphs[0]
            p.para_pr_id_ref = pid
            p.char_pr_id_ref = cid
            p.text = text
            for r in p.runs:
                r.char_pr_id_ref = cid
            return p
        return cell.add_paragraph(text, para_pr_id_ref=pid, char_pr_id_ref=cid)

    def table(self, rows, cols, widths_mm, bfid):
        t = self.d.add_table(rows, cols, width=round(sum(widths_mm) * MM), border_fill_id_ref=bfid)
        t.set_column_widths([round(w * MM) for w in widths_mm])
        for r in range(rows):
            for c in range(cols):
                t.set_cell_border_fill(r, c, bfid)
        return t

    def fit_table(self, t, rows_mm, pad_x, pad_y, split=False, **fmt):
        """행 높이와 셀 여백을 지정하고, 표를 담은 문단의 간격을 정한다."""
        hs = [round(h * MM) for h in rows_mm]
        for r, h in enumerate(hs):
            for c in range(t.column_count):
                cell = t.cell(r, c)
                cell.set_size(height=h)
                cell.set_margins(left=round(pad_x * MM), right=round(pad_x * MM),
                                 top=round(pad_y * MM), bottom=round(pad_y * MM))
        t.element.find("{*}sz").set("height", str(sum(hs)))
        if split:  # 글자처럼 취급하는 표는 쪽을 넘지 못하고 잘린다
            t.set_treat_as_char(False)
            # TABLE은 행 단위로 나눈다. 한 행이 쪽보다 길면 행 가운데서도 나뉘는 CELL이어야 잘리지 않는다
            t.element.set("pageBreak", "CELL" if max(rows_mm) > BODY_H - rows_mm[0] or len(rows_mm) == 1 else "TABLE")
            t.element.find("{*}outMargin").set("bottom", str(round((2 + fmt.get("spacing_after_pt", 0) * PT) * MM)))
        fmt.setdefault("line_spacing_percent", 100)
        p = self.d.paragraphs[-1]
        p.para_pr_id_ref = self.ps(**fmt)
        p.char_pr_id_ref = self.cs(1)
        for r in p.runs:
            r.char_pr_id_ref = self.cs(1)

    def picture(self, para, path, w_mm, max_h_mm):
        im = Image.open(path)
        data = io.BytesIO()
        fmt = "png" if path.suffix.lower() == ".png" else "jpg"
        if im.width > 2400:
            im = im.resize((2400, round(im.height * 2400 / im.width)), Image.LANCZOS)
        im.save(data, "PNG" if fmt == "png" else "JPEG", **({} if fmt == "png" else {"quality": 90}))
        w, h = w_mm, w_mm * im.height / im.width
        if h > max_h_mm:
            w, h = w * max_h_mm / h, max_h_mm
        iid = self.d.add_image(data.getvalue(), fmt)
        para.add_picture(iid, width=round(w * MM), height=round(h * MM))


BULLET = "• "


def body_atoms(H, L, src):
    """본문 블록을 쪽 계산 단위(Atom) 목록으로 바꾼다. 출력은 atom.emit이 맡는다."""
    atoms = []

    def para(text, size=11, bold=False, keep=False, before=0, after=0, left=0.0, first=0.0, ls=160, align=None):
        fmt = dict(line_spacing_percent=ls)
        if align:
            fmt["alignment"] = align
        if left:
            fmt["indent_left_mm"] = left
        if first:
            fmt["first_line_indent_mm"] = first
        if before:
            fmt["spacing_before_pt"] = before
        if after:
            fmt["spacing_after_pt"] = after
        if keep:
            fmt["keep_with_next"] = True

        def emit(a):
            H.para(text, size=size, bold=bold, **fmt, **({"page_break_before": True} if a.page_break else {}))
        n = sum(line_count(t, CW - left, size, bold) for t in str(text).split("\n"))
        atoms.append(Atom("para", [size * PT * ls / 100] * n, emit, lead=(before + after) * PT, keep=keep))

    def table(kind, rows, emit_cells, pad, caps, before=0, after=0, keep=False, fig=None):
        def emit(a):
            t = emit_cells(a)
            fmt = dict(spacing_before_pt=before, spacing_after_pt=after)
            if keep:
                fmt["keep_with_next"] = True
            if a.page_break:
                fmt["page_break_before"] = True
            H.fit_table(t, a.rows, *pad, split=a.split, **fmt)
        atoms.append(Atom(kind, rows, emit, lead=(before + after) * PT, caps=caps, keep=keep, fig=fig))

    def section(s):
        def cells(a):
            t = H.table(1, 3, [14, CW - 14 - 8, 8], H.bf(borders=[]))
            t.set_cell_border_fill(0, 0, H.bf(color="#214368", fill="#214368", borders=[]))
            t.set_cell_border_fill(0, 1, H.bf(color="#437fc1", fill="#dfeaf5", borders=["top", "bottom"]))
            t.set_cell_border_fill(0, 2, H.bf(color="#a0bee0", fill="#a0bee0", borders=[]))
            H.cell_para(t.cell(0, 0), s["num"], size=16, bold=True, color="#FFFFFF", alignment="CENTER")
            H.cell_para(t.cell(0, 1), s["title"], size=16, bold=True, alignment="LEFT")
            H.cell_para(t.cell(0, 2), "", size=11)
            return t
        h = cell_height([s["title"]], CW - 14 - 8 - 2 * CELL_X, 16, True, pad=1.2)
        table("section", [h], cells, (CELL_X, 1.2), None, before=18 if atoms else 0, after=5, keep=bool(s.get("blocks")))

    def box(b):
        alert = b.get("style") == "alert"
        items = [BULLET + str(it) for it in b.get("items", [])]

        def cells(a):
            bfid = H.bf(color="#f8c9b8" if alert else "#b8cde3", fill="#fff8f5" if alert else "#f7f9fb", width="0.2 mm")
            t = H.table(1, 1, [CW], bfid)
            c = t.cell(0, 0)
            first = True
            if b.get("title"):
                H.cell_para(c, b["title"], bold=True, color="#dc2626" if alert else "#214368")
                first = False
            for it in items:
                H.cell_para(c, it, first=first, indent_left_mm=3.5, first_line_indent_mm=-3.5, line_spacing_percent=LIST_LS)
                first = False
            return t
        w = CW - 2 * BOX_X
        n = sum(line_count(it, w - 3.5) for it in items)
        h = 11 * PT * (n * LIST_LS + (TBL_LS * line_count(b["title"], w, 11, True) if b.get("title") else 0)) / 100
        h += 2 * BOX_Y - (11 * PT * (LIST_LS - 100) / 100 if n else 0)
        table("box", [h], cells, (BOX_X, BOX_Y), [HEAD_GROW], before=6, after=6)

    def data_table(b):
        hdr, rows = b["header"], b["rows"]
        n = len(hdr)
        al = (b.get("align") or ["c"] * n) + ["c"] * n
        ws = b.get("widths") or [100 / n] * n
        wmm = [CW * x / sum(ws) for x in ws]
        rc = b.get("row_class") or []
        grid = [[str(h) for h in hdr]] + [
            [str(r[j]) if j < len(r) and r[j] is not None else "" for j in range(n)] for r in rows]
        cls = [None] + [rc[i] if i < len(rc) else None for i in range(len(rows))]
        amap = {"c": "CENTER", "r": "RIGHT", "l": "LEFT"}

        def cells(a):
            t = H.table(len(grid), n, wmm, H.bf(fill="#FFFFFF"))
            t.element.set("repeatHeader", "1")
            for i, r in enumerate(grid):
                fill = "#eef4fb" if i == 0 else {"total": "#f1f5f9", "highlight": "#fef2f2"}.get(cls[i])
                for j, v in enumerate(r):
                    if fill:
                        t.set_cell_border_fill(i, j, H.bf(fill=fill))
                    if i == 0:
                        t.cell(i, j).element.set("header", "1")
                    for k, ln in enumerate(v.split("\n")):
                        H.cell_para(t.cell(i, j), ln, bold=i == 0 or bool(cls[i]), first=(k == 0),
                                    alignment="CENTER" if i == 0 else amap.get(al[j], "CENTER"))
            return t
        hs = [max(cell_height(v.split("\n"), wmm[j] - 2 * CELL_X, 11, i == 0 or bool(cls[i])) for j, v in enumerate(r))
              for i, r in enumerate(grid)]
        if b.get("unit"):
            para(b["unit"], align="RIGHT", before=6, keep=True)
        note = b.get("note")
        table("table", hs, cells, (CELL_X, CELL_Y), [HEAD_GROW] + [ROW_GROW] * len(rows),
              before=0 if b.get("unit") else 6, after=0 if note else 8, keep=bool(note))
        if note:
            para(note, left=2, before=4, after=8)

    def figure(b):
        pth = src / b["src"]
        if not pth.exists():
            return
        with Image.open(pth) as im:
            ratio = im.height / im.width
        full = CW * ratio
        cap = b.get("caption", "")

        def cells(a):
            t = H.table(2, 1, [CW], H.bf(color="#cbd5e1", borders=[]))
            p = H.cell_para(t.cell(0, 0), "", alignment="CENTER", line_spacing_percent=100)
            H.picture(p, pth, CW, a.fig[0])
            H.cell_para(t.cell(1, 0), cap, alignment="CENTER")
            return t
        h = min(full, FIG_H)
        table("figure", [h + 2, cell_height([cap], CW, pad=1.0)], cells, (0, 1.0), None, before=6, after=6,
              fig=(h, max(h, min(full, FIG_H_MAX))))

    for s in L["sections"]:
        section(s)
        if len(atoms) == 1:
            atoms[0].page_break = True  # 표지 다음 쪽에서 시작
        for b in s.get("blocks", []):
            ty = b.get("type")
            if ty == "h3":
                para(b["text"], size=14, bold=True, left=2, before=10, after=2, keep=True)
            elif ty == "h4":
                para(b["text"], size=12, bold=True, left=4, before=4, keep=True)
            elif ty == "p":
                para(b["text"], left=6, ls=180)
            elif ty == "bullets":
                for it in b["items"]:
                    para(BULLET + str(it), left=9.5, first=-3.5, ls=LIST_LS)
            elif ty == "box":
                box(b)
            elif ty == "table":
                data_table(b)
            elif ty == "figure":
                figure(b)
    return atoms


def render_hwpx(L, src, out_path):
    H = Hw()
    d = H.d
    # ---- 표지
    for _ in range(6):
        H.para("", size=11)
    t = H.table(7, 1, [CW], H.bf(borders=[]))
    bars = ["#214368", "#437fc1", "#a0bee0", None, "#a0bee0", "#437fc1", "#214368"]
    for i, col in enumerate(bars):
        cell = t.cell(i, 0)
        if col:
            t.set_cell_border_fill(i, 0, H.bf(color=col, fill=col, borders=[]))
            cell.set_size(height=round(0.8 * MM))
            H.cell_para(cell, "", size=1, line_spacing_percent=100)
        else:
            t.set_cell_border_fill(i, 0, H.bf(color="#dfeaf5", fill="#dfeaf5", borders=[]))
            H.cell_para(cell, "", size=11, alignment="CENTER")
            H.cell_para(cell, PROJECT, size=15.5, bold=True, first=False, alignment="CENTER", spacing_after_pt=8)
            H.cell_para(cell, L["title"], size=26, bold=True, first=False, alignment="CENTER", line_spacing_percent=135)
            H.cell_para(cell, "", size=11, first=False, alignment="CENTER")
    for _ in range(3):
        H.para("", size=11)
    H.para(L.get("date") or DEFAULT_DATE, size=20, alignment="CENTER")
    for _ in range(14):
        H.para("", size=11)
    p = H.para("", size=20, alignment="CENTER", line_spacing_percent=100)
    if CI:
        H.picture(p, CI, 18, 18)
    p.add_run("   " + " ".join(AGENCY), char_pr_id_ref=H.cs(20, True))

    # ---- 본문: 요소마다 높이를 구해 쪽을 나누고, 남는 높이를 나눠 준 다음 출력한다
    atoms = body_atoms(H, L, src)
    before, after = fill_pages(atoms)
    for a in atoms:
        a.emit(a)
    d.set_page_number(format="page", align="CENTER", position="BOTTOM_CENTER", prefix="- ", suffix=" -")
    d.save_to_path(str(out_path))
    fix_fonts(out_path)
    return before, after


def fix_fonts(path):
    """모든 글자모양을 Noto Serif KR HWP 400/800으로 연결 (굵게는 800 글꼴로 대체)"""
    zin = zipfile.ZipFile(path)
    items = [(i, zin.read(i.filename)) for i in zin.infolist()]
    zin.close()
    out = []
    for info, data in items:
        if info.filename == "Contents/header.xml":
            h = data.decode("utf-8")
            def addfonts(m):
                body = m.group(2)
                n = len(re.findall(r"<hh:font ", body))
                extra = "".join(
                    f'<hh:font id="{n + k}" face="{f}" type="TTF" isEmbedded="0"><hh:typeInfo familyType="FCAT_MYUNGJO" weight="{w}" '
                    'proportion="4" contrast="0" strokeVariation="1" armStyle="1" letterform="1" midline="1" xHeight="1"/></hh:font>'
                    for k, (f, w) in enumerate([(HWP_FONT_400, 5), (HWP_FONT_800, 8)]))
                return m.group(1).replace(f'fontCnt="{n}"', f'fontCnt="{n + 2}"') + body + extra + "</hh:fontface>"
            nreg = None
            h2 = re.sub(r'(<hh:fontface lang="\w+" fontCnt="\d+">)(.*?)</hh:fontface>', addfonts, h, flags=re.S)
            nreg = len(re.findall(r"<hh:font ", re.search(r'<hh:fontface lang="HANGUL".*?</hh:fontface>', h, re.S).group(0)))
            def charpr(m):
                body = m.group(0)
                bold = "<hh:bold/>" in body
                fid = nreg + (1 if bold else 0)
                body = re.sub(r"<hh:fontRef [^/]*/>", "<hh:fontRef " + " ".join(
                    f'{k}="{fid}"' for k in ["hangul", "latin", "hanja", "japanese", "other", "symbol", "user"]) + "/>", body)
                return body.replace("<hh:bold/>", "")
            h2 = re.sub(r'<hh:charPr .*?</hh:charPr>', charpr, h2, flags=re.S)
            data = h2.encode("utf-8")
        out.append((info, data))
    with zipfile.ZipFile(path, "w") as z:
        for info, data in out:
            z.writestr(info, data, compress_type=info.compress_type)


# ---------------------------------------------------------------- QGZ
def render_qgz(L, src, out_dir, base):
    g = L.get("gis") or {}
    layers = [x for x in g.get("layers", []) if (src / x["path"]).exists()]
    if not layers:
        return None
    import fiona
    crs = g.get("crs", "EPSG:5186")
    gdir = out_dir / "gis"
    gdir.mkdir(exist_ok=True)
    tree, maps = [], []
    xyz_id = "osm_" + uuid.uuid4().hex[:8]
    for x in layers:
        sp = src / x["path"]
        dst = gdir / sp.name
        dst.write_bytes(sp.read_bytes())
        for ln in fiona.listlayers(str(sp)):
            with fiona.open(str(sp), layer=ln) as f:
                gt = (f.schema.get("geometry") or "Unknown").replace("3D ", "")
            geom = "Point" if "Point" in gt else ("Polygon" if "Polygon" in gt else "Line")
            lid = "l_" + uuid.uuid4().hex[:12]
            ds = f"./gis/{dst.name}|layername={ln}"
            name = x.get("name", ln) if len(fiona.listlayers(str(sp))) == 1 else f'{x.get("name", "")} {ln}'.strip()
            col = x.get("color", "#d62728").lstrip("#")
            rgb = ",".join(str(int(col[i:i + 2], 16)) for i in (0, 2, 4)) + ",255"
            wd = x.get("width", 0.6)
            if geom == "Point":
                sym = (f'<symbol type="marker" name="0" alpha="1"><layer class="SimpleMarker" enabled="1"><Option type="Map">'
                       f'<Option name="color" value="{rgb}" type="QString"/><Option name="size" value="2.4" type="QString"/>'
                       f'<Option name="name" value="circle" type="QString"/></Option></layer></symbol>')
            elif geom == "Polygon":
                sym = (f'<symbol type="fill" name="0" alpha="1"><layer class="SimpleFill" enabled="1"><Option type="Map">'
                       f'<Option name="color" value="{rgb[:-4]},60" type="QString"/><Option name="outline_color" value="{rgb}" type="QString"/>'
                       f'<Option name="outline_width" value="{wd}" type="QString"/></Option></layer></symbol>')
            else:
                sym = (f'<symbol type="line" name="0" alpha="1"><layer class="SimpleLine" enabled="1"><Option type="Map">'
                       f'<Option name="line_color" value="{rgb}" type="QString"/><Option name="line_width" value="{wd}" type="QString"/>'
                       f'</Option></layer></symbol>')
            tree.append(f'<layer-tree-layer id="{lid}" name="{html.escape(name)}" source="{html.escape(ds)}" providerKey="ogr" checked="Qt::Checked" expanded="1"/>')
            maps.append(f'<maplayer type="vector" geometry="{geom}"><id>{lid}</id><datasource>{html.escape(ds)}</datasource>'
                        f'<layername>{html.escape(name)}</layername><srs><spatialrefsys><authid>{crs}</authid></spatialrefsys></srs>'
                        f'<provider encoding="UTF-8">ogr</provider><renderer-v2 type="singleSymbol"><symbols>{sym}</symbols></renderer-v2></maplayer>')
    xyz = "type=xyz&amp;url=https://tile.openstreetmap.org/%7Bz%7D/%7Bx%7D/%7By%7D.png&amp;zmax=19&amp;zmin=0"
    tree.append(f'<layer-tree-layer id="{xyz_id}" name="OpenStreetMap" source="{xyz}" providerKey="wms" checked="Qt::Checked" expanded="0"/>')
    maps.append(f'<maplayer type="raster"><id>{xyz_id}</id><datasource>{xyz}</datasource><layername>OpenStreetMap</layername>'
                f'<srs><spatialrefsys><authid>EPSG:3857</authid></spatialrefsys></srs><provider>wms</provider></maplayer>')
    qgs = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f'<qgis projectname="{html.escape(L["title"])}" version="3.34.0">'
           f'<title>{html.escape(L["title"])}</title>'
           f'<projectCrs><spatialrefsys><authid>{crs}</authid></spatialrefsys></projectCrs>'
           f'<layer-tree-group>{"".join(tree)}</layer-tree-group>'
           f'<projectlayers>{"".join(maps)}</projectlayers>'
           '<properties><Paths><Absolute type="bool">false</Absolute></Paths></properties></qgis>')
    q = out_dir / f"{base}.qgz"
    with zipfile.ZipFile(q, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.qgs", qgs)
    return q


def main(src, out):
    global CI, PROJECT, AGENCY
    src, out = Path(src), Path(out)
    L = json.loads((src / "letter.json").read_text(encoding="utf-8"))
    PROJECT = L.get("project", "")
    AGENCY = L.get("agency", "")
    if L.get("ci"):
        ci = Path(L["ci"])
        CI = ci if ci.is_absolute() else (src / ci)
        if not CI.exists():
            sys.exit(f"CI 파일 없음: {CI}")
    out.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[\\/:*?"<>|]', "", f'검토레터_{L["title"]}')
    (out / f"{base}.html").write_text(render_html(L, src), encoding="utf-8")
    before, after = render_hwpx(L, src, out / f"{base}.hwpx")
    fdir = out / "삽도"
    for s in L["sections"]:
        for b in s.get("blocks", []):
            if b.get("type") == "figure" and (src / b["src"]).exists():
                fdir.mkdir(exist_ok=True)
                im = Image.open(src / b["src"]).convert("RGB")
                cap = re.sub(r'[\\/:*?"<>|]', "", b.get("caption", Path(b["src"]).stem))[:60]
                im.save(fdir / f"{cap}.jpg", quality=92)
    q = render_qgz(L, src, out, base)
    print("한글 본문 쪽별 예상 여백 mm (조정 전 -> 후):", ", ".join(f"{a:.0f}->{b:.0f}" for a, b in zip(before, after)))
    print("OK", out, "qgz" if q else "")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
