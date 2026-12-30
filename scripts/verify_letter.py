#!/usr/bin/env python3
"""레터 본문 검증: korean-yunmun HB + 제출문 금지 LT-1/2/3 + 보고 문체 RT + 보고 노이즈 RN.

- HB-1: 가운뎃점 나열 0회
- HB-2: ~가 아닌/~가 아니라/Not X but Y 0회
- LT-1: 상세 파일명·확장자(.dxf/.pdf 등) 본문 명시 금지
- LT-2: 엑셀 특정 셀(C57 등) 본문 명시 금지
- LT-3: 좌표계 특정 명시(EPSG:5186 등) 본문 명시 금지
- RT-1: 작업 메모성 표현(확인 필요, 불일치, 매칭 등) 금지 (FAIL)
- RT-2: 구어체 금지 (까보니, 암튼 등은 FAIL, 나머지는 WARN)
- RT-3: 요구하는 말투(회신 바람 등) 지양 (WARN)
- RN-1: 문단, 불렛, 상자 항목 하나에 단위 수치 3개 이상 (WARN)
- RN-2: 서술 전체에서 서로 다른 단위 수치 6개 이상 (WARN)
- RN-3: 표의 수치가 서술에 3개 이상 반복 (WARN, --letter에서만)

사용:
  python scripts/verify_letter.py --before original.txt --after edited.txt
  python scripts/verify_letter.py --letter <원고폴더>/letter.json [--before original.txt]
  --letter만 주면 본문 자체 검사(HB/LT 잔존 검사), --before/--after를 같이 주면 변경률·서법도 검사.
  RT/RN은 큰따옴표 안의 직접 인용을 빼고 본다.
  --after(일반 텍스트)는 한 줄을 항목 하나로 본다. RN-2는 줄별 수치를 전체에서 합산한다.
"""
import argparse
import difflib
import json
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path

MIDDLE_DOT_ENUM_RE = re.compile(r"[가-힣A-Za-z0-9]\s*[·ㆍ•]\s*[가-힣A-Za-z0-9]")

NOT_X_BUT_Y_PATTERNS = [
    re.compile(r"(?:단순한|단순히)?\s*[^\n,.!?]{1,40}(?:이|가)\s*아닌\s+[^\n,.!?]{1,40}"),
    re.compile(r"(?:단순한|단순히)?\s*[^\n,.!?]{1,40}(?:이|가)\s*아니라\s+[^\n,.!?]{1,40}"),
    re.compile(r"[^\n,.!?]{1,30}라기보다(?:는)?\s+[^\n,.!?]{1,30}"),
    re.compile(r"것이\s*아니라"),
    re.compile(r"\b(?:it'?s\s+)?not\s+(?:just|only|merely)?\s*[^.!?\n]{1,60},?\s+(?:but|it'?s)\s+", re.IGNORECASE),
]

# LT-1: 확장자 언급. 한글 조사(와/를/에서)가 바로 붙어도 검출되게 \b 대신 영숫자 부정 전방탐색을 쓴다.
LT1_EXT_RE = re.compile(
    r"\.(?:dxf|dwg|pdf|hwp|hwpx|hwt|xls|xlsx|xlsm|csv|inp|rpt|gpkg|qgz|qgs|shp|shx|dbf|nwd|rvt|net|pgp|png|jpg|jpeg|tif|tiff)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
# 파일명처럼 보이는 토큰: 슬래시/역슬래시 포함 + 확장자, 또는 한글+확장자
LT1_PATH_RE = re.compile(
    r"(?:[\w가-힣\-()\[\]]+[\\/])?[\w가-힣\-()\[\]]+\.(?:dxf|dwg|pdf|hwp|hwpx|xls|xlsx|gpkg|qgz|png|jpg|jpeg)(?![A-Za-z0-9])",
    re.IGNORECASE,
)

# LT-2: 엑셀 셀 주소. C57, $C$57, C57:D78, Sheet1!A1 등. 그림 1, 2.0 같은 것은 제외.
LT2_CELL_RE = re.compile(r"(?<![가-힣A-Za-z0-9])\$?[A-Z]{1,3}\$?\d{1,4}(?::\$?[A-Z]{1,3}\$?\d{1,4})?(?![0-9])")
LT2_KO_RE = re.compile(r"[A-Z]{1,3}\s*열\s*\d+\s*행|\d+\s*행\s*[A-Z]{1,3}\s*열|셀\s*\$?[A-Z]{1,3}\$?\d+|\$?[A-Z]{1,3}\$?\d+\s*셀|시트\s*!|![A-Z]+\d+")
# 오탐 제외: 그림/표/식 번호, 버전, 등급 표기 뒤 숫자 등은 셀 후보에서 뺀다.
LT2_ALLOW_RE = re.compile(r"^(?:[A-Z]{1,2}\d{4,}|\d+[A-Z])$")
# D + 호칭지름은 관경 표기(D150)로 보고 셀 후보에서 뺀다. D7, D57처럼 호칭지름이 아닌 값은 계속 잡는다.
LT2_PIPE_RE = re.compile(r"^D(?:50|65|75|80|100|125|150|200|250|300|350|400|450|500|600|700|800|900)$")

# LT-3: 좌표계 특정 표기
LT3_EPSG_RE = re.compile(r"EPSG\s*:?\s*\d{3,5}", re.IGNORECASE)
LT3_CODE_RE = re.compile(r"(?<![0-9])(?:5186|5181|5174|5179|4326|3857|4737)(?![0-9])")
LT3_DATUM_RE = re.compile(r"중부원점|동부원점|서부원점|GRS\s*80|Bessel|베셀|UTM\s*-?\s*K|카텍|Katec", re.IGNORECASE)

S1_TELL_PATTERNS = {
    "em_dash": re.compile(r"—| -- "),
    "double_passive": re.compile(r"되어지[고며는다졌]|지게\s*된다|보여진[다]"),
    "ko_in_terms_of": re.compile(r"에\s*있어서|에\s*있어\s"),
    "ko_stock_closer": re.compile(r"결론적으로|요약하자면|요약하면|시사하는\s*바가\s*크|라고\s*할\s*수\s*있"),
    "chatbot_residue": re.compile(r"도움이\s*되셨|I hope this helps|Let me know if you have", re.IGNORECASE),
}

OBLIGATION_RE = re.compile(r"해야\s*한다|해야\s*합니다|할\s*필요가\s*있다")
HEDGING_RE = re.compile(r"일\s*수\s*있다|로\s*보인다|가능성이\s*있다|할\s*수도\s*있다")

# 한글에는 \b가 통하지 않으므로 "조사(최대 2개) + 한글 아님"으로 낱말 끝을 판정한다.
KO_END = (
    r"(?=(?:은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|까지|부터|보다|마다|씩|당|및|이며|이고|이나|이라|이라는|"
    r"이다|입니다|임|인|이었다|였다|이내|이상|이하|미만|초과|정도|가량|때문){0,2}(?![가-힣]))"
)

# 큰따옴표 직접 인용. 같은 길이로 가려 위치를 유지한다.
QUOTE_RE = re.compile(r"“[^”\n]*”|\"[^\"\n]*\"")

# RT-1: 작업 메모성 표현. 한 곳이 두 번 잡히지 않게 긴 표현을 앞에 둔 단일 패턴으로 쓴다.
RT1_MEMO_RE = re.compile(
    r"실측(?:치|값)?(?:이|은)?\s*아님(?![가-힣])"
    r"|추정(?:치|값)?임(?![가-힣])|추정(?:치|값)(?:이다|입니다)|\(\s*추정(?:치|값)\s*\)"
    r"|(?:추후\s*)?(?<![가-힣])(?:재|미)?확인(?:이|은)?\s*(?:필요(?!성)|요망)"
    r"|(?:추후\s*)?(?:재)?(?:확인|검토)(?:이|가|은|는)?\s*(?:필요(?!성)|요망)"
    r"|추후\s*(?:재)?확인"
    r"|(?<![가-힣])(?:재|미)확인"
    r"|(?:미\s?)?매칭(?!\s?펀드)"
    r"|불일치"
    r"|정합성|정합\s*여부"
    r"|(?<![A-Za-z])(?i:TBD|TODO)(?![A-Za-z])"
    r"|(?<![가-힣])아님(?=\s*(?:[.。,;)\]]|$))"
)

# RT-2: 구어체. FAIL은 보고서에 쓸 여지가 없는 말만 둔다.
RT2_FAIL_RE = re.compile(r"(?<![가-힣])까\s?(?:보니|봤더니)|뭐시기|암튼")
RT2_WARN_RE = re.compile(
    # "추천안 한 가지", "1안 한정", "제안한"은 부정 부사 "안"이 아니다.
    r"(?<![가-힣A-Za-z0-9])안\s?(?:(?:한|된)(?!\s*가지)(?![가-힣])|(?:함|됨)(?![가-힣])|한다|된다|했|됐)"
    r"|근거(?:가|는|도)\s*부족"
    r"|기(?:가|는|도|에는|에)?\s*(?:어려[움운워웠울]|어렵)"
    r"|(?:(?<![가-힣])|(?<=선정)|(?<=변경)|(?<=채택)|(?<=제외)|(?<=추천)|(?<=적용)|(?<=결정))이유(?:다(?![가-힣])|" + KO_END + ")" +
    r"|나뉨|나뉜다|나뉘어|나뉩니다"
    r"|없어서(?!는)"
)

# RT-3: 요구하는 말투. "회신 요청에 따라", "회신 요청 공문"처럼 경위를 쓴 문장은 뺀다.
RT3_DEMAND_RE = re.compile(
    r"(?:결정|선택|선정)(?:하여|해|하고|한\s*후|\s*후)\s*회신(?:을)?(?:\s*(?:요청|바람|바랍니다|부탁|요망))?"
    r"|(?:회신|결정)(?:을|를)?\s*(?:요청|바람|바랍니다|부탁|요망)(?!\s?(?:에\s*(?:따|의|대)|공문|문서))"
    r"|(?:회신|결정)(?:하여|해)\s*주시"
)

# RN: 단위 수치. 연도, 쪽수, 조문, 등급, 그림/표 번호는 단위 목록에 없어 세지 않는다.
# 단위 -> (대표 단위, 환산 배수). 1.2 km와 1,200 m를 같은 수치로 본다.
UNITS_LATIN = {
    "km": ("m", "1000"), "㎞": ("m", "1000"), "m": ("m", "1"), "cm": ("m", "0.01"), "㎝": ("m", "0.01"),
    "mm": ("m", "0.001"), "㎜": ("m", "0.001"),
    "km²": ("m²", "1000000"), "km2": ("m²", "1000000"), "㎢": ("m²", "1000000"), "ha": ("m²", "10000"),
    "m²": ("m²", "1"), "m2": ("m²", "1"), "㎡": ("m²", "1"),
    "cm²": ("cm²", "1"), "cm2": ("cm²", "1"), "mm²": ("mm²", "1"), "mm2": ("mm²", "1"),
    "m³": ("m³", "1"), "m3": ("m³", "1"), "㎥": ("m³", "1"),
    "%": ("%", "1"), "％": ("%", "1"), "%p": ("%p", "1"), "‰": ("‰", "1"),
    "t": ("t", "1"), "ton": ("t", "1"), "kg": ("t", "0.001"), "L": ("L", "1"), "ℓ": ("L", "1"),
}
UNITS_LATIN.update({u: (u, "1") for u in (
    "g", "mg", "kgf", "kN", "kPa", "MPa", "kW", "MW", "kWh", "℃", "°C", "dB", "ppm")})
UNITS_KO = {
    "원": ("원", "1"), "퍼센트": ("%", "1"), "미터": ("m", "1"), "킬로미터": ("m", "1000"), "톤": ("t", "1"),
    "배": ("배", "1"), "개소": ("개소", "1"), "곳": ("개소", "1"), "건": ("건", "1"), "명": ("명", "1"),
    "세대": ("세대", "1"), "가구": ("가구", "1"), "시간": ("시간", "1"),
}
SCALES = {"조": 10**12, "억": 10**8, "천만": 10**7, "백만": 10**6, "십만": 10**5, "만": 10**4, "천": 10**3}


def _alt(words):
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_SCALE = f"(?:{_alt(SCALES)})"
_VALUE = rf"{_NUM}(?:\s?{_SCALE}(?:\s?{_NUM}\s?{_SCALE}?){{0,3}})?"
_PER = rf"(?:/(?:{_alt(UNITS_LATIN)}|시간|개소|일|시|분|초|월|년|인|min|sec|day|hr|h|s|d))?"
_UNIT = rf"(?:(?:{_alt(UNITS_LATIN)}){_PER}(?![A-Za-z0-9²³])|(?:{_alt(UNITS_KO)}){_PER}{KO_END})"
UNIT_RE = re.compile(rf"(?<![A-Za-z가-힣]){_UNIT}")
# "3~5 m", "3 m ~ 5 m"는 수치 1개로 센다. 앞에 영문이 붙은 D150, STA.1+200 등은 대상이 아니다.
QTY_RE = re.compile(
    rf"(?<![0-9A-Za-z])(?<!\d[.,+])(?:(?P<lo>{_VALUE})(?:\s?{_UNIT})?\s?[~∼～〜–-]\s?)?(?P<hi>{_VALUE})\s?(?P<unit>{_UNIT})"
)
# 그림 1, 표 2 바로 뒤 숫자는 번호로 본다. "목표 30%"는 낱말 "표"가 아니므로 센다.
NUMBERING_BEFORE_RE = re.compile(r"(?:그림|(?<![가-힣])(?:별표|표|식|제)|No\.?)\s*$")

# 길이 단위는 관경과 치수를 단위만으로 가를 수 없다. 기본은 치수로 세고, 아래 경우만 관경으로 보고 뺀다.
# - "관경", "내경" 같은 말이 바로 앞에 있으면 mm, cm, m 모두 관경이다.
# - D, Ø, 관종명(PE관, 강관)이 바로 앞에 있거나 관 이름이 바로 뒤에 오면 mm만 관경이다("강관 200 m"는 연장).
# "관 상단 600 mm"는 치수로 센다.
PIPE_LABEL_RE = re.compile(
    r"(?:관경|구경|직경|내경|외경|호칭경|지름)(?:은|는|이|가)?[\s:=(]*(?:약\s*)?$"
)
PIPE_BEFORE_RE = re.compile(r"(?:(?<![A-Za-z])(?:DN|D)|[ØøφΦ∅]|(?:PE|PVC|강|주철)관)[\s:=(]*$")
PIPE_AFTER_RE = re.compile(
    r"^\s?(?:(?:덕타일|스테인리스|신설|기존|기설|노후|[A-Z]{2,5})\s?)*[가-힣]{0,6}관(?:로|거|망|경)?" + KO_END
)
# "관경 150 mm에서 300 mm로"처럼 이어진 같은 단위 수치는 앞뒤 수치의 관경 판정을 따른다.
PIPE_LINK_RE = re.compile(r"^(?:\s|,|/|→|->|~|에서|부터|및|와|과|또는)+$")

# RN-3: 값이 수량이 아닌 열과 행. "관경별 연장", "1등급", "북쪽 옹벽"은 수량이 든 칸이므로 빼지 않는다.
TABLE_SKIP_RE = re.compile(
    r"(?:관경|구경|직경|내경|외경|호칭경|지름|연도|년도|등급|번호|순번|연번|조문)$|^(?:쪽|쪽수|No\.?|구분|구간|지점)$",
    re.IGNORECASE,
)

RN1_MAX_PER_ITEM = 2
RN2_MAX_KEY_NUMBERS = 5
RN3_MIN_REPEATS = 3


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").strip()


def find_matches(pattern: re.Pattern, text: str):
    return [m.group(0).strip() for m in pattern.finditer(text)]


def filter_cell_hits(hits):
    out = []
    for h in hits:
        hh = h.strip("$")
        # 1-2글자+숫자 형태만 셀 후보로 본다. 3글자 이상 영문은 단어일 가능성.
        m = re.fullmatch(r"([A-Z]{1,2})(\d{1,4})", hh)
        if not m:
            # 범위형(C57:D78)은 유지
            if ":" in h:
                out.append(h)
            continue
        letters, digits = m.groups()
        # 한 글자 열 + 1-3자리 행이 전형적인 셀 지칭. 그 외는 버린다.
        if len(letters) == 1 and 1 <= len(digits) <= 3:
            # 단위·등급 오탐 제외: M, MM 뒤 숫자 등은 이미 패턴상 제외되나 이중 방어
            out.append(h)
        elif len(letters) == 2 and 1 <= len(digits) <= 3:
            out.append(h)
    # 그림1/표1 같은 것은 LT2_CELL_RE에 안 잡히므로 여기까지 오지 않음
    filtered = [h for h in out if not LT2_ALLOW_RE.match(h.strip("$")) and not LT2_PIPE_RE.match(h)]
    return filtered


def extract_letter_text(letter_path: Path) -> str:
    data = json.loads(letter_path.read_text(encoding="utf-8"))
    parts = []
    for sec in data.get("sections", []):
        if sec.get("num"):
            parts.append(str(sec["num"]))
        if sec.get("title"):
            parts.append(str(sec["title"]))
        for b in sec.get("blocks", []):
            t = b.get("type")
            if t in ("h3", "h4", "p"):
                parts.append(str(b.get("text", "")))
            elif t in ("bullets", "box"):
                parts.append(str(b.get("title", "")))
                parts.extend(str(x) for x in b.get("items", []))
            elif t == "table":
                parts.extend(str(x) for x in b.get("header", []))
                for row in b.get("rows", []):
                    parts.extend(str(x) for x in row)
                if b.get("unit"):
                    parts.append(str(b["unit"]))
                if b.get("note"):
                    parts.append(str(b["note"]))
            elif t == "figure":
                # src는 출력되지 않는 내부 경로이므로 본문에 넣지 않는다.
                parts.append(str(b.get("caption", "")))
    return "\n".join(parts)


def mask_quotes(text: str) -> str:
    return QUOTE_RE.sub(lambda m: "\0" * len(m.group(0)), text)


def with_context(text: str, start: int, end: int, width: int = 15) -> str:
    left, right = max(0, start - width), min(len(text), end + width)
    ctx = ("..." if left else "") + text[left:right].strip() + ("..." if right < len(text) else "")
    return f"{text[start:end].strip()} (문맥: {ctx})"


def clean_segment(value) -> str:
    """셀 안 줄바꿈까지 공백으로 펴서 한 줄로 만든다."""
    return re.sub(r"\s+", " ", normalize("" if value is None else str(value)))


def text_segments(text: str):
    """일반 텍스트를 줄 단위 (종류, 문구)로 나눈다. 마크다운 표 줄은 서술에서 뺀다."""
    out = []
    for line in normalize(text).splitlines():
        line = clean_segment(line)
        if line:
            out.append(("other" if line.startswith("|") else "item", line))
    return out


def letter_segments(data: dict):
    """RT/RN용 (종류, 문구) 목록과 표 목록. figure의 src, sources, worklog, gis는 넣지 않는다.

    종류: item(문단, 불렛, 상자 항목) / head(소제목, 상자 제목) / other(RT만 보는 제목, 표, 캡션)
    """
    segs, tables = [("other", data.get("title"))], []
    for sec in data.get("sections", []):
        segs.append(("other", sec.get("title")))
        for b in sec.get("blocks", []):
            t = b.get("type")
            if t == "p":
                segs.append(("item", b.get("text")))
            elif t in ("h3", "h4"):
                segs.append(("head", b.get("text")))
            elif t in ("bullets", "box"):
                segs.append(("head", b.get("title")))
                segs.extend(("item", x) for x in b.get("items", []))
            elif t == "table":
                tables.append(b)
                segs.extend(("other", x) for x in b.get("header", []))
                for row in b.get("rows", []):
                    segs.extend(("other", x) for x in row)
                segs.append(("other", b.get("unit")))
                segs.append(("other", b.get("note")))
            elif t == "figure":
                segs.append(("other", b.get("caption")))
    cleaned = [(kind, clean_segment(x)) for kind, x in segs]
    return [(kind, x) for kind, x in cleaned if x], tables


def find_tone_hits(pattern: re.Pattern, segments):
    return [with_context(s, *m.span()) for _, s in segments for m in pattern.finditer(mask_quotes(s))]


def parse_value(text: str) -> Decimal:
    """'12억 3,000만' 같은 한글 자릿수까지 더해 값으로 바꾼다."""
    total = Decimal(0)
    for num, scale in re.findall(rf"({_NUM})\s?({_SCALE})?", text):
        total += Decimal(num.replace(",", "")) * SCALES.get(scale, 1)
    return total


def unit_base(unit: str):
    """단위를 (대표 단위, 배수)로 바꾼다. '/일' 같은 분모는 그대로 붙인다."""
    head, slash, per = unit.partition("/")
    base, factor = UNITS_LATIN.get(head) or UNITS_KO[head]
    return base + slash + per, Decimal(factor)


def find_quantities(text: str):
    """단위 수치 목록. 각 항목은 text, span, raw(적힌 값들), values(환산값들), unit(대표 단위)."""
    found = []
    for m in QTY_RE.finditer(mask_quotes(text)):
        if NUMBERING_BEFORE_RE.search(text[:m.start()]):
            continue
        base, factor = unit_base(m.group("unit"))
        raw = tuple(parse_value(v) for v in (m.group("lo"), m.group("hi")) if v)
        found.append({
            "text": m.group(0), "span": m.span(), "raw": raw, "unit": base,
            "values": tuple(v * factor for v in raw),
            "written": m.group("unit"),
        })
    pipe = []
    for q in found:
        before, after = text[:q["span"][0]], text[q["span"][1]:]
        is_pipe = q["unit"] == "m" and PIPE_LABEL_RE.search(before)
        if q["written"] in ("mm", "㎜"):
            is_pipe = is_pipe or PIPE_BEFORE_RE.search(before) or PIPE_AFTER_RE.search(after)
        pipe.append(bool(is_pipe))
    n = len(found)
    links = [(i, i + 1) for i in range(n - 1)]
    for a, b in links + [(b, a) for a, b in reversed(links)]:
        first, second = found[min(a, b)], found[max(a, b)]
        if pipe[a] and first["written"] == second["written"] and PIPE_LINK_RE.match(text[first["span"][1]:second["span"][0]]):
            pipe[b] = True
    return [q for q, is_pipe in zip(found, pipe) if not is_pipe]


def cell_units(label: str):
    """'연장(km)', '(단위: mm)'처럼 괄호 안에 적힌 단위."""
    return [unit_base(m.group(0)) for part in re.findall(r"\(([^)]*)\)", label) for m in UNIT_RE.finditer(part)]


def table_numbers(tables):
    """표 수치를 (단위를 아는 값, 단위를 모르는 값) 두 집합으로 모은다.

    단위는 셀, 열 머리글, 행 첫 칸, table.unit 순으로 찾는다.
    """
    known, bare = set(), set()
    for b in tables:
        header = [clean_segment(x) for x in b.get("header", [])]
        rows = [[clean_segment(x) for x in row] for row in b.get("rows", [])]
        table_unit = [unit_base(m.group(0)) for m in UNIT_RE.finditer(clean_segment(b.get("unit")))]
        for cells in [header] + rows:
            row_label = cells[0] if cells and cells is not header else ""
            for i, cell in enumerate(cells):
                col = header[i] if i < len(header) and cells is not header else ""
                # 행 첫 칸은 "관경"처럼 이름만 있을 때 뺀다. "관경 150 mm", "1등급" 행의 수량은 남긴다.
                labels = [col] + ([] if re.search(r"\d", row_label) else [row_label])
                if any(TABLE_SKIP_RE.search(re.sub(r"\s*\(.*", "", x)) for x in labels):
                    continue
                rest = cell
                for q in find_quantities(cell):
                    known.update((v, q["unit"]) for v in q["values"])
                    rest = rest.replace(q["text"], " ", 1)
                # 단위 없는 숫자는 숫자만 적힌 칸에서만 읽는다(구간명, 규격 속 숫자 제외).
                if cells is header or re.search(r"[A-Za-z가-힣]", re.sub(r"^약\s*", "", rest)):
                    continue
                units = cell_units(col) or cell_units(row_label) or table_unit
                for num in re.findall(_NUM, rest):
                    v = parse_value(num)
                    if units:
                        known.update((v * factor, base) for base, factor in units)
                    elif v >= 10 and not re.fullmatch(r"(?:19|20)\d\d", num):
                        # 단위를 모르면 한 자리 수와 연도는 우연히 겹치기 쉬워 뺀다.
                        bare.add(v)
    return known, bare


def check_noise(segments, tables):
    """RN-1 과밀 항목, RN-2 서술의 서로 다른 수치, RN-3 표와 겹친 수치."""
    known, bare = table_numbers(tables)
    dense, key_numbers, repeats = [], {}, {}
    for kind, text in segments:
        if kind == "other":
            continue
        qs = find_quantities(text)
        if kind == "item" and len(qs) > RN1_MAX_PER_ITEM:
            short = text if len(text) <= 40 else text[:40] + "..."
            dense.append(f"{len(qs)}개 [{', '.join(q['text'] for q in qs)}] (문맥: {short})")
        for q in qs:
            key = (q["values"], q["unit"])
            key_numbers.setdefault(key, q["text"])
            if all((v, q["unit"]) in known or r in bare for v, r in zip(q["values"], q["raw"])):
                repeats.setdefault(key, with_context(text, *q["span"]))
    return dense, list(key_numbers.values()), list(repeats.values())


def compute_change_rate(before: str, after: str) -> float:
    if not before:
        return 0.0
    ratio = difflib.SequenceMatcher(None, before, after).ratio()
    return round((1.0 - ratio) * 100.0, 2)


def verify_text(before: str, after: str, segments=None, tables=()) -> dict:
    """segments와 tables는 letter_segments() 결과. 없으면 after를 줄 단위로 나눠 RT/RN을 본다."""
    before_n = normalize(before)
    after_n = normalize(after)
    change_rate = compute_change_rate(before_n, after_n) if before_n else 0.0

    middle_dots = find_matches(MIDDLE_DOT_ENUM_RE, after_n)
    not_x_but_y = []
    for pat in NOT_X_BUT_Y_PATTERNS:
        not_x_but_y.extend(find_matches(pat, after_n))

    lt1 = sorted(set(find_matches(LT1_EXT_RE, after_n) + find_matches(LT1_PATH_RE, after_n)))
    lt2_raw = find_matches(LT2_CELL_RE, after_n)
    lt2 = sorted(set(filter_cell_hits(lt2_raw) + find_matches(LT2_KO_RE, after_n)))
    lt3 = sorted(
        set(
            find_matches(LT3_EPSG_RE, after_n)
            + find_matches(LT3_CODE_RE, after_n)
            + find_matches(LT3_DATUM_RE, after_n)
        )
    )

    s1_hits = {}
    for name, pat in S1_TELL_PATTERNS.items():
        hits = find_matches(pat, after_n)
        if hits:
            s1_hits[name] = hits

    if segments is None:
        segments = text_segments(after)
    rt1 = find_tone_hits(RT1_MEMO_RE, segments)
    rt2_fail = find_tone_hits(RT2_FAIL_RE, segments)
    rt2_warn = find_tone_hits(RT2_WARN_RE, segments)
    rt3 = find_tone_hits(RT3_DEMAND_RE, segments)
    rn1, rn2, rn3 = check_noise(segments, tables)

    warnings = []
    failures = []
    if middle_dots:
        failures.append(f"HB-1 VIOLATION: middle-dot enumeration ({len(middle_dots)} hits)")
    if not_x_but_y:
        failures.append(f"HB-2 VIOLATION: '~가 아닌/~가 아니라/Not X but Y' ({len(not_x_but_y)} hits)")
    if lt1:
        failures.append(f"LT-1 VIOLATION: file name/extension in body ({len(lt1)} hits)")
    if lt2:
        failures.append(f"LT-2 VIOLATION: excel cell ref in body ({len(lt2)} hits)")
    if lt3:
        failures.append(f"LT-3 VIOLATION: CRS/EPSG in body ({len(lt3)} hits)")
    if rt1:
        failures.append(f"RT-1 VIOLATION: working-memo wording ({len(rt1)} hits)")
    if rt2_fail:
        failures.append(f"RT-2 VIOLATION: colloquial wording ({len(rt2_fail)} hits)")

    if before_n:
        if change_rate >= 50.0:
            failures.append(f"P0 ABORT: change_rate {change_rate}% >= 50%")
        elif change_rate > 30.0:
            warnings.append(f"P0 WARN: change_rate {change_rate}% > 30%")

    if s1_hits:
        warnings.append(f"S1 TELLS REMAINING: {', '.join(s1_hits.keys())}")

    if before_n:
        before_ob = len(OBLIGATION_RE.findall(before_n))
        after_ob = len(OBLIGATION_RE.findall(after_n))
        if before_ob > 0 and after_ob == 0:
            warnings.append("MOOD WARN: obligation markers disappeared")
        before_hd = len(HEDGING_RE.findall(before_n))
        after_hd = len(HEDGING_RE.findall(after_n))
        if before_hd > 0 and after_hd == 0:
            warnings.append("MOOD WARN: hedging markers disappeared")

    if rt2_warn:
        warnings.append(f"RT-2 WARN: colloquial wording ({len(rt2_warn)} hits)")
    if rt3:
        warnings.append(f"RT-3 WARN: demanding tone ({len(rt3)} hits)")
    if rn1:
        warnings.append(f"RN-1 WARN: more than {RN1_MAX_PER_ITEM} figures in one item ({len(rn1)} items)")
    if len(rn2) > RN2_MAX_KEY_NUMBERS:
        warnings.append(f"RN-2 WARN: {len(rn2)} distinct figures in narrative > {RN2_MAX_KEY_NUMBERS}")
    if len(rn3) >= RN3_MIN_REPEATS:
        warnings.append(f"RN-3 WARN: {len(rn3)} table figures repeated in narrative")

    if failures:
        status, exit_code = "FAIL", 2
    elif warnings:
        status, exit_code = "WARN", 1
    else:
        status, exit_code = "PASS", 0

    return {
        "status": status,
        "exit_code": exit_code,
        "change_rate_pct": change_rate,
        "hb1_middle_dot_hits": middle_dots,
        "hb2_not_x_but_y_hits": not_x_but_y,
        "lt1_file_hits": lt1,
        "lt2_cell_hits": lt2,
        "lt3_crs_hits": lt3,
        "s1_hits": s1_hits,
        "rt1_memo_hits": rt1,
        "rt2_colloquial_hits": rt2_fail,
        "rt2_colloquial_warn_hits": rt2_warn,
        "rt3_demand_hits": rt3,
        "rn1_dense_items": rn1,
        # rn2, rn3은 기준 이하라도 찾은 수치를 보여준다. 경고 여부는 warnings로 판단한다.
        "rn2_key_numbers": rn2,
        "rn3_table_repeats": rn3,
        "warnings": warnings,
        "failures": failures,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify kr-review-letter body (HB + LT bans, RT tone, RN noise).")
    ap.add_argument("--before", help="Path to original text")
    ap.add_argument("--after", help="Path to edited text")
    ap.add_argument("--letter", help="Path to letter.json (checks sections body)")
    args = ap.parse_args()

    segments, tables = None, ()
    if args.letter:
        segments, tables = letter_segments(json.loads(Path(args.letter).read_text(encoding="utf-8")))
        after_text = extract_letter_text(Path(args.letter))
        before_text = Path(args.before).read_text(encoding="utf-8") if args.before else ""
        # --after가 있으면 letter 대신 그 파일을 본문으로 쓴다
        if args.after and not args.before:
            after_text = Path(args.after).read_text(encoding="utf-8")
            segments, tables = None, ()
    else:
        if not args.after:
            print("need --after <file> or --letter <letter.json>", file=sys.stderr)
            return 2
        after_text = Path(args.after).read_text(encoding="utf-8")
        before_text = Path(args.before).read_text(encoding="utf-8") if args.before else ""

    result = verify_text(before_text, after_text, segments, tables)
    try:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except UnicodeEncodeError:
        # cp949 콘솔에 없는 문자가 있으면 \u 표기로 낸다. 예외 종료 코드 1이 WARN으로 읽히는 것을 막는다.
        print(json.dumps(result, ensure_ascii=True, indent=2))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
