#!/usr/bin/env python3
"""레터 본문 검증: korean-yunmun HB + 제출문 금지 LT-1/2/3.

- HB-1: 가운뎃점 나열 0회
- HB-2: ~가 아닌/~가 아니라/Not X but Y 0회
- LT-1: 상세 파일명·확장자(.dxf/.pdf 등) 본문 명시 금지
- LT-2: 엑셀 특정 셀(C57 등) 본문 명시 금지
- LT-3: 좌표계 특정 명시(EPSG:5186 등) 본문 명시 금지

사용:
  python scripts/verify_letter.py --before original.txt --after edited.txt
  python scripts/verify_letter.py --letter <원고폴더>/letter.json [--before original.txt]
  --letter만 주면 본문 자체 검사(HB/LT 잔존 검사), --before/--after를 같이 주면 변경률·서법도 검사.
"""
import argparse
import difflib
import json
import re
import sys
import unicodedata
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
    filtered = [h for h in out if not LT2_ALLOW_RE.match(h.strip("$"))]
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
                parts.append(str(b.get("caption", "")))
                parts.append(str(b.get("src", "")))
    return "\n".join(parts)


def compute_change_rate(before: str, after: str) -> float:
    if not before:
        return 0.0
    ratio = difflib.SequenceMatcher(None, before, after).ratio()
    return round((1.0 - ratio) * 100.0, 2)


def verify_text(before: str, after: str) -> dict:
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
        "warnings": warnings,
        "failures": failures,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify kr-review-letter body (HB + LT bans).")
    ap.add_argument("--before", help="Path to original text")
    ap.add_argument("--after", help="Path to edited text")
    ap.add_argument("--letter", help="Path to letter.json (checks sections body)")
    args = ap.parse_args()

    if args.letter:
        after_text = extract_letter_text(Path(args.letter))
        before_text = Path(args.before).read_text(encoding="utf-8") if args.before else ""
        # --after가 있으면 letter 대신 그 파일을 본문으로 쓴다
        if args.after and not args.before:
            after_text = Path(args.after).read_text(encoding="utf-8")
    else:
        if not args.after:
            print("need --after <file> or --letter <letter.json>", file=sys.stderr)
            return 2
        after_text = Path(args.after).read_text(encoding="utf-8")
        before_text = Path(args.before).read_text(encoding="utf-8") if args.before else ""

    result = verify_text(before_text, after_text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
