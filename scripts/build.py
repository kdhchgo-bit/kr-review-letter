"""검토 레터 렌더러: letter.json -> HTML(단일 파일) + HWPX + QGZ + 삽도 JPG

사용: python -I scripts/build.py <원고폴더> <출력폴더>
원고폴더에는 letter.json, figs/, gis/ 가 있다. 스키마는 references/letter-schema.md.
"""
import base64, html, io, json, os, re, sys, uuid, zipfile
from pathlib import Path
from PIL import Image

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


def render_hwpx(L, src, out_path):
    H = Hw()
    d = H.d
    CW = 180  # 본문 폭 mm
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

    # ---- 본문
    fig_w = CW - 6
    first_sec = True
    for s in L["sections"]:
        if not first_sec:
            H.para("", size=11)
        t = H.table(1, 3, [14, CW - 14 - 8, 8], H.bf(borders=[]))
        t.set_cell_border_fill(0, 0, H.bf(color="#214368", fill="#214368", borders=[]))
        t.set_cell_border_fill(0, 1, H.bf(color="#437fc1", fill="#dfeaf5", borders=["top", "bottom"]))
        t.set_cell_border_fill(0, 2, H.bf(color="#a0bee0", fill="#a0bee0", borders=[]))
        H.cell_para(t.cell(0, 0), s["num"], size=16, bold=True, color="#FFFFFF", alignment="CENTER")
        H.cell_para(t.cell(0, 1), s["title"], size=16, bold=True, alignment="LEFT")
        H.cell_para(t.cell(0, 2), "", size=11)
        if first_sec:
            # 표지 다음 쪽에서 시작
            idx = len(d.paragraphs) - 1
            d.set_paragraph_format(paragraph_index=idx, page_break_before=True)
            first_sec = False
        for b in s.get("blocks", []):
            ty = b.get("type")
            if ty == "h3":
                H.para(b["text"], size=14, bold=True, indent_left_mm=2, spacing_before_pt=10, spacing_after_pt=2, keep_with_next=True)
            elif ty == "h4":
                H.para(b["text"], size=12, bold=True, indent_left_mm=4, spacing_before_pt=4, keep_with_next=True)
            elif ty == "p":
                H.para(b["text"], indent_left_mm=6, line_spacing_percent=180)
            elif ty == "bullets":
                for it in b["items"]:
                    H.para(BULLET + it, indent_left_mm=9.5, first_line_indent_mm=-3.5, line_spacing_percent=180)
            elif ty == "box":
                alert = b.get("style") == "alert"
                bfid = H.bf(color="#f8c9b8" if alert else "#b8cde3", fill="#fff8f5" if alert else "#f7f9fb", width="0.2 mm")
                H.para("", size=6)
                t = H.table(1, 1, [CW - 4], bfid)
                c = t.cell(0, 0)
                first = True
                if b.get("title"):
                    H.cell_para(c, b["title"], bold=True, color="#dc2626" if alert else "#214368")
                    first = False
                for it in b.get("items", []):
                    H.cell_para(c, BULLET + it, first=first, indent_left_mm=3.5, first_line_indent_mm=-3.5, line_spacing_percent=180)
                    first = False
            elif ty == "table":
                hdr = b["header"]
                n = len(hdr)
                al = (b.get("align") or ["c"] * n) + ["c"] * n
                ws = b.get("widths") or [100 / n] * n
                tw = CW - 4
                wmm = [tw * x / sum(ws) for x in ws]
                if b.get("unit"):
                    H.para(b["unit"], alignment="RIGHT", spacing_before_pt=6, keep_with_next=True)
                else:
                    H.para("", size=6)
                rows = b["rows"]
                t = H.table(len(rows) + 1, n, wmm, H.bf(fill="#FFFFFF"))
                hb = H.bf(fill="#eef4fb")
                for j, h in enumerate(hdr):
                    t.set_cell_border_fill(0, j, hb)
                    H.cell_para(t.cell(0, j), str(h), bold=True, alignment="CENTER")
                rc = b.get("row_class") or []
                amap = {"c": "CENTER", "r": "RIGHT", "l": "LEFT"}
                for i, r in enumerate(rows):
                    cl = rc[i] if i < len(rc) else None
                    fb = {"total": H.bf(fill="#f1f5f9"), "highlight": H.bf(fill="#fef2f2")}.get(cl)
                    for j in range(n):
                        v = str(r[j]) if j < len(r) and r[j] is not None else ""
                        if fb:
                            t.set_cell_border_fill(i + 1, j, fb)
                        lines = v.split("\n")
                        for k, ln in enumerate(lines):
                            H.cell_para(t.cell(i + 1, j), ln, bold=bool(cl), first=(k == 0), alignment=amap.get(al[j], "CENTER"))
                if b.get("note"):
                    H.para(b["note"], indent_left_mm=2, spacing_before_pt=2)
                H.para("", size=6)
            elif ty == "figure":
                pth = src / b["src"]
                if not pth.exists():
                    continue
                H.para("", size=6)
                t = H.table(2, 1, [fig_w], H.bf(color="#cbd5e1", borders=[]))
                p = H.cell_para(t.cell(0, 0), "", alignment="CENTER", line_spacing_percent=100)
                H.picture(p, pth, fig_w - 4, 150)
                H.cell_para(t.cell(1, 0), b.get("caption", ""), alignment="CENTER")
    d.set_page_number(format="page", align="CENTER", position="BOTTOM_CENTER", prefix="- ", suffix=" -")
    d.save_to_path(str(out_path))
    fix_fonts(out_path)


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
    render_hwpx(L, src, out / f"{base}.hwpx")
    fdir = out / "삽도"
    for s in L["sections"]:
        for b in s.get("blocks", []):
            if b.get("type") == "figure" and (src / b["src"]).exists():
                fdir.mkdir(exist_ok=True)
                im = Image.open(src / b["src"]).convert("RGB")
                cap = re.sub(r'[\\/:*?"<>|]', "", b.get("caption", Path(b["src"]).stem))[:60]
                im.save(fdir / f"{cap}.jpg", quality=92)
    q = render_qgz(L, src, out, base)
    print("OK", out, "qgz" if q else "")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
