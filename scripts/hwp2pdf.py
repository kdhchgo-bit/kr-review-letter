"""한글(Hancom Office)로 HWPX를 열어 PDF로 저장해 실제 출력 모양을 확인한다. Windows + 한글 설치 필요.

사용: python -I scripts/hwp2pdf.py <파일.hwpx> [...]
각 파일 옆에 <이름>_hwp.pdf 를 만들고 열기 결과와 쪽수를 출력한다.
"""
import os
import sys

from pyhwpx import Hwp

hwp = Hwp(visible=False)
try:
    for f in sys.argv[1:]:
        f = os.path.abspath(f)
        pdf = os.path.splitext(f)[0] + "_hwp.pdf"
        ok = hwp.open(f)
        hwp.save_as(pdf, "PDF")
        print(ok, hwp.PageCount, pdf)
finally:
    hwp.quit()
