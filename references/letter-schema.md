# letter.json 원고 스키마

`scripts/build.py`가 읽는 원고 형식이다. 원고 폴더 하나에 레터 하나를 둔다.

```
<원고폴더>/
├─ letter.json
├─ figs/*.jpg     삽도 (가로 2400px 이상, 흰 배경)
└─ gis/*.gpkg     좌표가 있는 자료일 때만. qgz 프로젝트가 이 레이어를 참조한다
```

## 최상위 필드

| 필드 | 필수 | 설명 |
|---|---|---|
| project | ○ | 표지 사업명 (예: ○○배수지 기본 및 실시설계용역) |
| agency | ○ | 표지 하단 기관명 (예: ○○시). 한글에서는 글자 사이를 띄워 조판함 |
| ci |  | 기관 심벌 이미지 경로. 원고폴더 기준 상대경로 또는 절대경로. 비우면 기관명만 표시 |
| title | ○ | 표지 제목이자 파일명 (`검토레터_<title>`) |
| date |  | 표지 연월. 비우면 조판한 날의 연월 |
| sections | ○ | 절 목록 |
| gis |  | qgz 생성용 레이어 정보 |
| sources, worklog |  | 근거 파일 목록과 작업 기록. 본문에는 출력하지 않음 |

## sections

```json
{"num": "2.0", "title": "검토 내용", "blocks": [ ... ]}
```

| type | 필드 | 출력 |
|---|---|---|
| h3 | text | 항 제목 14pt |
| h4 | text | 세부 항목 12pt |
| p | text | 본문 문단 |
| bullets | items[] | 불렛 목록 (내어쓰기, 줄간격 180%) |
| box | style(`solid`/`alert`), title, items[] | 의견 상자. alert는 연적색 |
| table | header[], rows[][], align[], widths[], unit, row_class[], note | 수치·설명표 |
| figure | src, caption | 2행 1열 도면틀 (그림 + 캡션) |

- table.align: `c` 중앙, `l` 왼쪽, `r` 오른쪽. widths는 비율(합계 무관).
- table.row_class: 행마다 `null`, `"total"`(합계, 회청색), `"highlight"`(판정 강조, 연적색).
- 셀 안 줄바꿈은 `\n`.
- 그림 번호는 레터 전체에서 1부터 순차로 캡션에 직접 쓴다: `그림 1. 대상과 표시 내용`.
- 본문(sections)에는 상세 파일명·확장자(.dxf/.pdf 등), 엑셀 셀(C57 등), 좌표계 특정 표기(EPSG:5186 등)를 쓰지 않는다. 자세한 금지 기준은 [윤문 기준](../editing.md) LT-1/2/3을 본다. 작업 메모성 표현과 구어체, 수치 밀도는 [보고 문체 기준](report-style.md) RT, RN을 본다.
- 첨부도 별도 필드 없이 뒤쪽 절로 쓴다.

## worklog

문자열 배열이다. 확인하지 못한 사항은 한 건을 한 줄로, `미확인 사항: 대상 / 사유 / 결론에 미치는 영향` 형식으로 적는다.

```json
"worklog": [
 "도면과 대장의 연장을 대조함",
 "미확인 사항: 매설물 위치 / 관련 도면 미입수 / 간섭 시 1안 적용 곤란. 의뢰자 보고 대상"
]
```

- 판단을 바꿀 수 있는 건에는 '의뢰자 보고 대상'을 붙이고 레터와 별도로 알린다.
- 결론에 영향을 주는 전제는 본문에도 '적용 기준'이나 '전제 조건'으로 쓴다.
- RN에 따라 본문에서 뺀 수치는 옮긴 곳(표, 첨부, 엑셀)을 적는다.

## gis

```json
{"crs": "EPSG:5186", "note": "좌표계 추정 근거",
 "layers": [{"path": "gis/boundary.gpkg", "name": "부지경계", "color": "#d62728", "width": 0.6}]}
```

- GPKG 안의 레이어를 모두 등록하고, 점·선·면에 맞는 단일 심벌을 지정한다.
- OpenStreetMap XYZ 배경을 함께 넣는다. 경로는 qgz 기준 상대경로(`./gis/...`)다.
- 국내 도면 좌표는 대부분 EPSG:5186(중부원점 GRS80)이다. 구 도면은 EPSG:5181·5174일 수 있으니 기준점 하나를 경위도로 바꿔 실제 위치와 대조한다.
- `crs`와 `note`는 QGZ 조판용 내부 값이다. 본문·표·캡션·주석에는 출력하지 않는다. 좌표 근거는 `gis.note`와 `worklog`에만 남긴다([윤문 기준](../editing.md) LT-3).

전체 예시는 [examples/sample/letter.json](../examples/sample/letter.json).
