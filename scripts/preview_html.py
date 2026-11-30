"""HTML 레터를 브라우저(Edge)로 A4 PDF 출력하고 앞쪽 몇 쪽을 PNG로 저장한다.

사용: python -I scripts/preview_html.py <출력폴더> [쪽수=4]
"""
import sys
from pathlib import Path

import fitz
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
pages = int(sys.argv[2]) if len(sys.argv) > 2 else 4
html = next(out.glob("*.html"))
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    pg = b.new_page()
    pg.goto(html.resolve().as_uri())
    pg.wait_for_timeout(500)
    pg.pdf(path=str(out / "_html.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
    b.close()
doc = fitz.open(out / "_html.pdf")
print("html pages", doc.page_count)
for i in range(min(doc.page_count, pages)):
    doc[i].get_pixmap(dpi=60).save(str(out / f"_h{i}.png"))
