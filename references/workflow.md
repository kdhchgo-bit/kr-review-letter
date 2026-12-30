# 원자료 폴더에서 레터까지: 일괄 작성 절차

검토 보고서 없이 도면·해석파일·PDF만 남은 폴더 여러 개를 레터로 만드는 절차다.
원고 작성(판단)과 조판(양식)을 나눠서, 폴더가 많아도 양식이 하나로 유지되게 한다.

## 1. 원고 작성 — 폴더마다 하나씩, 병렬

폴더 하나를 에이전트(또는 작업자) 하나에 맡긴다. 각자 할 일:

1. 폴더의 파일을 모두 나열하고 원자료를 읽는다. 원본은 읽기 전용으로 두고 변환은 복사본으로 한다.
2. 검토 목적 → 현황·검토 내용 → 검토 결과 및 의견 순으로 [letter.json](letter-schema.md)을 쓴다. 3~5개 절, 표지 제외 A4 3~6쪽. 쓰기 전에 쪽마다 기억할 한 가지와 본문, 첨부, 엑셀에 둘 내용을 [보고 문체 기준](report-style.md)으로 나눈다.
3. 삽도를 `figs/`에, 좌표가 있으면 대상 객체를 `gis/*.gpkg`로 저장한다.
4. [윤문 기준](../editing.md)을 적용한다. 원자료에서 확인한 수치만 쓴다. 확인하지 못한 것은 `worklog`에 미확인 사항으로 적고, 판단을 바꿀 수 있으면 의뢰자에게 따로 보고한다. 결론에 영향을 주는 전제는 본문에 '적용 기준'이나 '전제 조건'으로 쓴다. [korean-yunmun](https://github.com/kdhchgo-bit/korean-yunmun) 4단계(스캔 → 교정 → 검증 → 출력)를 따르고, HB-1/HB-2와 LT-1(상세 파일명·확장자 금지)/LT-2(엑셀 셀 금지)/LT-3(좌표계 특정 금지), RT-1(작업 메모성 표현 금지)/RT-2(구어체 금지)/RT-3(요구하는 말투 지양), RN-1/2/3(수치 밀도, 핵심 수치 수, 표 중복)을 지킨다. 본문 후보가 나오면 `python scripts/verify_letter.py --letter <원고폴더>/letter.json`으로 검사한다.
5. 제출 본문에는 상세 파일명(.dxf/.pdf 등), 엑셀 셀(C57 등), 좌표계 특정 표기(EPSG:5186 등)를 쓰지 않는다. 정확한 파일·셀·좌표 근거는 `sources`, `worklog`, `gis.note`에만 남긴다.
6. 보고자용 말하기 요점 3~4개와 예상 질문을 레터와 별도로 전달한다.

에이전트에게 줄 지시에는 이 문서와 스키마, 담당 폴더, 폴더 특성(어떤 파일을 읽어 무엇을 비교할지) 한두 줄을 넣는다.

### 원자료별 읽는 법

| 자료 | 방법 |
|---|---|
| dwg | ODA File Converter로 DXF 변환 → `ezdxf`로 레이어·치수·문자·좌표 읽기. 삽도는 matplotlib로 검토 범위만 그림 |
| pdf | PyMuPDF로 텍스트 추출, 도면 쪽은 200~330dpi로 렌더링해 삽도로 씀 |
| hwp | `hwp5txt` (pyhwp) |
| xls / xlsx | `xlrd` / `openpyxl` |
| EPANET .inp | 텍스트 파싱. [COORDINATES]로 관망도, 필요하면 직접 재해석해 결과 대조 |
| nwd, rvt, .net, .pgp | 전용 프로그램 형식. 같은 내용의 pdf·png를 대신 씀 |

ODA 변환 예: `ODAFileConverter.exe "<입력폴더>" "<출력폴더>" ACAD2018 DXF 0 1 "<파일.dwg>"` — 입력폴더에는 변환할 복사본만 둔다.

## 2. 조판 — 한 번에

```
python -I scripts/build.py <원고폴더> <출력폴더>
```

출력: `검토레터_<제목>.html`(그림·CI 내장 단일 파일), `.hwpx`, `삽도/*.jpg`, gis가 있으면 `.qgz` + `gis/`.

## 3. 확인

```
python scripts/verify_letter.py --letter <원고폴더>/letter.json
python -I scripts/hwp2pdf.py <출력폴더>/*.hwpx     # 한글로 열어 PDF 저장, 쪽수 출력
python -I scripts/preview_html.py <출력폴더>        # Edge로 A4 출력, 앞 4쪽 PNG
```

표지 CI·기관명, 절 제목 띠, 표 테두리와 단위, 그림과 캡션이 같은 쪽에 있는지, 글꼴이 명조로 나오는지 본다. 검증은 HB-1/HB-2/LT-1/LT-2/LT-3/RT-1과 RT-2의 명백한 구어 0건, 변경률 30% 이하 권장, 50% 미만 필수다. RT-2의 나머지, RT-3, RN-1/2/3은 WARN이며 고치거나 남긴 사유를 `worklog`에 적는다.

이어서 사람이 볼 것:

- 논리: [논리 점검 목록](report-style.md#5-논리-점검-목록)으로 기준부터 추천안까지 이어지는지 본다.
- 쪽 배치: [RL-1~RL-6](report-style.md#7-rl-쪽-배치와-시인성)에 따라 첨부 끝 쪽까지 확인한다. 쪽 번호 위 빈 공간 5~25mm, 넘침 0이 목표다. `python -I scripts/check_layout.py <레터.html 또는 한글출력본.pdf> --out <PNG폴더>`로 쪽마다 재고, 저장된 PNG를 모두 눈으로 본다. `build.py`로 만든 한글 출력본은 표지에도 쪽 번호가 있으므로 `--cover first`를 붙인다.
- HWPX 여백: `build.py`는 표 행 높이를 내용 줄 수에 맞추고 쪽마다 남는 높이를 그림과 표 행에 나눠 준다. 긴 표는 행 단위로 나뉘고 머리행이 반복된다. '쪽별 예상 여백'에서 마지막 쪽을 빼고 25mm를 넘는 쪽이 있으면 블록 순서나 그림 비율을 조정한다. 이 값은 글꼴 폭으로 계산한 추정이므로 한글 출력본으로 다시 잰다.
- 보고: 미확인 사항 가운데 판단을 바꿀 수 있는 것을 의뢰자에게 알렸는지 본다.

## 환경과 주의사항

- Python: `python-hwpx`, `pillow`, `ezdxf`, `geopandas`, `fiona`, `PyMuPDF`, `lxml`, (확인용) `pyhwpx`, `playwright`.
- **한글 글꼴**: 한글은 가변 글꼴(NotoSerifKR-VF)을 인식하지 못해 함초롬바탕으로 바뀐다. 정적 굵기 글꼴 `Noto Serif KR HWP 400`·`Noto Serif KR HWP 800`을 설치해 두면 build.py가 모든 글자모양을 이 두 글꼴로 연결한다(굵게 = 800 글꼴).
- **python-hwpx 표 기본값**: 셀 높이 1mm, 셀 여백 미적용, 글자처럼 취급이다. 표를 직접 만들 때는 cellSz 높이, hasMargin, treatAsChar를 함께 지정한다.
- **python-hwpx 6.x**: `ensure_run_style(font=...)`의 글꼴 지정이 header.xml에 반영되지 않는다. build.py는 저장 후 header.xml의 fontface와 charPr fontRef를 직접 고친다. 새 charPr는 속성 순서가 `<hh:charPr height=... id=...>`라 `id`로 시작한다고 가정한 정규식은 놓친다.
- 채움 없는 borderFill은 셀 테두리가 빠질 수 있어 표 본문 셀에 흰색 채움을 준다.
- QGIS가 없으면 qgz는 열어보지 못한 상태로 남는다. 삽도 JPG는 QGIS 조판 대신 matplotlib 렌더링이므로, QGIS가 있으면 qgz를 열어 조판을 다시 내보내는 편이 좋다.
- 기관 CI는 해당 기관이 배포한 파일을 쓰고 비율을 유지한다. 원본 jpg에 여러 변형이 함께 있으면 컬러 심벌만 잘라 흰 배경을 투명 처리해 쓴다.
