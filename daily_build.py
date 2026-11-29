#!/usr/bin/env python3
"""
마켓레이더 v2 — 데이터 수집 & 사이트 데이터 생성

기존 market-radar(1세대)의 daily_build.py + telegram_report.py 를 통합한 무료 버전입니다.
표준 라이브러리만으로 동작하므로 별도 패키지 설치가 필요 없습니다.

수집 항목
  1. KCIF 국제금융속보 (제목 + 원문 링크)  — 실패해도 나머지는 계속 진행
  2. 공개 RSS 뉴스 (연합뉴스 경제 / 매일경제 증권 / 구글뉴스 / WSJ Markets)
  3. 시세 15종 (미국 7 · 한국 4 · 자산 3 + 원/엔) — Yahoo Finance Chart API + 네이버금융
  4. 5년 히스토리(차트용) 누적

출력 (public/data/)
  summary.json      상단 요약 (그룹별 시세)
  news.json         주요 뉴스
  YYYY-MM-DD.json   일별 브리핑 (AI 분석은 키가 있을 때만)
  reports.json      일별 브리핑 목록
  historical/*.json 차트용 시계열

사용법
  python daily_build.py                       # 수집 + 데이터 생성 (AI는 키 있을 때만)
  python daily_build.py --no-ai               # AI 생략
  python daily_build.py --snapshot-only       # 요약/뉴스만 갱신 (일별 리포트는 건드리지 않음)
  python daily_build.py --news-only           # 뉴스 소스 동작 테스트
  python daily_build.py --backfill-history    # 없는 지표의 5년 히스토리 생성
  python daily_build.py --date 2026-11-27     # 날짜 강제 지정
  python daily_build.py --deploy              # git add/commit/push (기본은 비활성)
                                              # 단, GitHub Actions(GITHUB_ACTIONS=true)에서는 자동 수행

AI 분석 (선택)
  환경변수 중 하나만 있으면 자동으로 붙습니다.
    GEMINI_API_KEY     (기본 모델 gemini-2.5-flash)
    OPENAI_API_KEY     (기본 모델 gpt-4o-mini)
    ANTHROPIC_API_KEY  (기본 모델 claude-sonnet-4-5)
  AI_PROVIDER / AI_MODEL 로 직접 지정할 수도 있습니다.
  키가 없거나 호출이 실패하면 AI 섹션은 아예 만들지 않습니다(사이트에 오류 문구 없음).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date as date_cls, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

KST = timezone(timedelta(hours=9))   # 한국 표준시(서머타임 없음) — Windows에서도 tzdata 불필요
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "public" / "data"
HIST_DIR = DATA_DIR / "historical"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# 사이트/데이터에 남기지 않아야 하는 문자열은 저장소에 쓰지 않는다.
# 검수는 `.forbidden`(git 제외) 또는 FORBIDDEN_TERMS 환경변수로 수행한다 — tools/check_forbidden.py 참고.

# ── 시세 정의 ─────────────────────────────────────────────────────
# source: yahoo | naver_index | naver_fx
TICKERS = {
    "sp500":   {"label": "S&P 500",      "group": "us",    "source": "yahoo", "sym": "^GSPC",    "prefix": "",  "decimals": 1, "limit": 7},
    "nasdaq":  {"label": "나스닥",        "group": "us",    "source": "yahoo", "sym": "^IXIC",    "prefix": "",  "decimals": 1, "limit": 8},
    "dow":     {"label": "다우존스",      "group": "us",    "source": "yahoo", "sym": "^DJI",     "prefix": "",  "decimals": 1, "limit": 7},
    "vix":     {"label": "VIX",          "group": "us",    "source": "yahoo", "sym": "^VIX",     "prefix": "",  "decimals": 2, "limit": 50},
    "dxy":     {"label": "달러인덱스",     "group": "us",    "source": "yahoo", "sym": "DX-Y.NYB", "prefix": "",  "decimals": 2, "limit": 3},
    "us10y":   {"label": "미국 10년물",    "group": "us",    "source": "yahoo", "sym": "^TNX",     "prefix": "",  "decimals": 3, "limit": 15},
    "usdjpy":  {"label": "USD/JPY",      "group": "us",    "source": "yahoo", "sym": "USDJPY=X", "prefix": "",  "decimals": 2, "limit": 4},
    "kospi":   {"label": "KOSPI",        "group": "kr",    "source": "naver_index", "code": "KOSPI",  "prefix": "",  "decimals": 2},
    "kosdaq":  {"label": "KOSDAQ",       "group": "kr",    "source": "naver_index", "code": "KOSDAQ", "prefix": "",  "decimals": 2},
    "usd_krw": {"label": "원/달러",       "group": "kr",    "source": "yahoo", "sym": "USDKRW=X", "prefix": "₩", "decimals": 1, "limit": 5},
    "jpy_krw": {"label": "원/엔(100엔)",   "group": "kr",    "source": "naver_fx", "code": "FX_JPYKRW", "prefix": "₩", "decimals": 1},
    "gold":    {"label": "금",            "group": "asset", "source": "yahoo", "sym": "GC=F",      "prefix": "$", "decimals": 1, "limit": 8},
    "wti":     {"label": "WTI 원유",      "group": "asset", "source": "yahoo", "sym": "CL=F",      "prefix": "$", "decimals": 2, "limit": 12},
    "btc":     {"label": "비트코인",       "group": "asset", "source": "yahoo", "sym": "BTC-USD",  "prefix": "$", "decimals": 0, "limit": 20},
}

GROUPS = [
    {"key": "us",    "label": "미국", "icon": "🇺🇸",
     "items": ["sp500", "nasdaq", "dow", "vix", "dxy", "us10y", "usdjpy"]},
    {"key": "kr",    "label": "한국", "icon": "🇰🇷",
     "items": ["kospi", "kosdaq", "usd_krw", "jpy_krw"]},
    {"key": "asset", "label": "자산", "icon": "🏦",
     "items": ["gold", "wti", "btc"]},
]

DEFAULT_MAX_PCT = 10

def _gnews(query: str) -> str:
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(query)
            + "&hl=ko&gl=KR&ceid=KR:ko")


# 실제 응답을 확인한 소스만 넣는다 (2026-11 확인).
# - 연합뉴스 마켓: 증시·금리·유가·환율 기사만 올라오는 피드 (가장 안정적)
# - 구글뉴스 검색: 국내 언론사 기사를 주제별로 묶어서 받음
# - 매일경제 전체 피드·WSJ 마켓 피드는 잡기사/오래된 기사가 섞여 제외
RSS_SOURCES = [
    {"name": "연합뉴스", "url": "https://www.yna.co.kr/rss/market.xml", "limit": 5},
    {"name": "구글뉴스", "url": _gnews("코스피 OR 코스닥"), "limit": 3},
    {"name": "구글뉴스", "url": _gnews("미국 증시 OR 나스닥"), "limit": 3},
    {"name": "구글뉴스", "url": _gnews("환율 OR 국제유가 OR 금값"), "limit": 2},
]

KCIF_LIST = "https://www.kcif.or.kr/front/board/listBoardMsg.do?boardId=73"
KCIF_BASE = "https://www.kcif.or.kr"

# 뉴스 편집 원칙: 통신사·신문사 피드만 쓰고, 클릭 유도형 집계 채널은 제외한다.
EXCLUDED_SOURCES = {"네이버페이 머니스토리", "뉴닉"}
# 연예·사회성 기사처럼 시장과 무관한 제목은 걸러낸다.
NEGATIVE_KEYWORDS = ["눈물", "생방", "연예", "아이돌", "드라마", "예능", "수능", "육아",
                     "다이어트", "몰카", "성범죄", "화장실", "부고"]

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


# ════════════════════════════════════════════════════════════════
# 공통 유틸
# ════════════════════════════════════════════════════════════════

def now_kst() -> datetime:
    return datetime.now(KST)


def http_get(url: str, timeout: int = 20, headers: dict | None = None) -> bytes:
    hdrs = {"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
        return resp.read()


def http_post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 90) -> dict:
    body = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json", "User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def load_json(path: Path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def fmt_value(v: float, prefix: str, decimals: int) -> str:
    return f"{prefix}{v:,.{decimals}f}"


# ════════════════════════════════════════════════════════════════
# 1. 시세
# ════════════════════════════════════════════════════════════════

def _yahoo_result(sym: str, range_: str = "5d") -> dict:
    """Yahoo Finance Chart API. query2 → query1 순으로 재시도."""
    last_err = None
    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        url = (f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym, safe='')}"
               f"?interval=1d&range={range_}")
        for _ in range(2):
            try:
                data = json.loads(http_get(url, timeout=25))
                return data["chart"]["result"][0]
            except Exception as e:  # 429/네트워크/일시 오류
                last_err = e
                time.sleep(1.2)
    raise RuntimeError(f"Yahoo 조회 실패({sym}): {last_err}")


def fetch_yahoo_quote(sym: str) -> dict | None:
    try:
        res = _yahoo_result(sym, "5d")
        meta = res.get("meta", {})
        price = meta.get("regularMarketPrice")
        pct = meta.get("regularMarketChangePercent")
        if price is None or pct is None:
            closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
            if len(closes) < 2:
                return None
            prev, price = closes[-2], closes[-1]
            pct = (price - prev) / prev * 100 if prev else 0.0
        return {"value": float(price), "pct": float(pct)}
    except Exception as e:
        print(f"    · 야후 조회 실패({sym}): {e}")
        return None


def fetch_naver_index(code: str) -> dict | None:
    try:
        url = f"https://polling.finance.naver.com/api/realtime/domestic/index/{code}"
        d = json.loads(http_get(url, timeout=15, headers={"Referer": "https://finance.naver.com/"}))["datas"][0]
        value = float(d["closePriceRaw"])
        pct = abs(float(d["fluctuationsRatioRaw"]))
        if "하락" in d.get("compareToPreviousPrice", {}).get("text", ""):
            pct = -pct
        return {"value": value, "pct": pct}
    except Exception as e:
        print(f"    · 네이버 지수 조회 실패({code}): {e}")
        return None


def fetch_naver_fx(code: str) -> dict | None:
    try:
        url = f"https://api.stock.naver.com/marketindex/exchange/{code}"
        d = json.loads(http_get(url, timeout=15,
                                headers={"Referer": "https://finance.naver.com/marketindex/"}))["exchangeInfo"]
        value = float(d["closePrice"].replace(",", ""))
        pct = abs(float(d["fluctuationsRatio"]))
        if "하락" in d.get("fluctuationsType", {}).get("text", ""):
            pct = -pct
        return {"value": value, "pct": pct}
    except Exception as e:
        print(f"    · 네이버 환율 조회 실패({code}): {e}")
        return None


def fetch_quotes() -> dict:
    print("  시세 수집 중…")
    quotes: dict[str, dict] = {}
    for key, cfg in TICKERS.items():
        src = cfg["source"]
        if src == "naver_index":
            q = fetch_naver_index(cfg["code"])
        elif src == "naver_fx":
            q = fetch_naver_fx(cfg["code"])
        else:
            q = fetch_yahoo_quote(cfg["sym"])
        time.sleep(0.25)

        if not q:
            continue

        # 데이터 안전장치: 비정상 등락폭은 "확인중"으로 내려보낸다.
        if src == "yahoo":
            limit = cfg.get("limit", DEFAULT_MAX_PCT)
            suspect = abs(q["pct"]) > limit
            if suspect:
                print(f"    ⚠️ {key} 등락률 {q['pct']:+.2f}% (기준 ±{limit}% 초과) — 확인중 처리")
        else:
            suspect = q["value"] <= 0

        sign = "+" if q["pct"] >= 0 else ""
        quotes[key] = {
            "value": fmt_value(q["value"], cfg["prefix"], cfg["decimals"]),
            "change": f"{sign}{q['pct']:.2f}%",
            "_raw": q["value"],
            "_pct": q["pct"],
            "_suspect": suspect,
        }
    print(f"  수집 완료: {len(quotes)}/{len(TICKERS)}종목")
    return quotes


# ════════════════════════════════════════════════════════════════
# 2. 히스토리(차트) 누적
# ════════════════════════════════════════════════════════════════

def fetch_yahoo_history(sym: str, decimals: int, years: str = "5y") -> list[dict]:
    res = _yahoo_result(sym, years)
    ts = res.get("timestamp") or []
    closes = res["indicators"]["quote"][0].get("close") or []
    rows: dict[str, float] = {}
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = datetime.fromtimestamp(t, timezone.utc).date().isoformat()
        rows[d] = round(float(c), decimals)
    return [{"d": d, "v": v} for d, v in sorted(rows.items())]


def _hist_path(key: str) -> Path:
    return HIST_DIR / f"{key}.json"


def history_skeleton(key: str) -> dict:
    cfg = TICKERS[key]
    return {"key": key, "label": cfg["label"], "prefix": cfg["prefix"],
            "decimals": cfg["decimals"], "updated": "", "data": []}


def backfill_history(keys: list[str] | None = None) -> None:
    """없는 지표의 5년 히스토리를 생성한다."""
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    for key in keys or list(TICKERS):
        path = _hist_path(key)
        if path.exists():
            continue
        cfg = TICKERS[key]
        doc = history_skeleton(key)
        if key == "jpy_krw":
            krw = load_json(_hist_path("usd_krw"), {}) or {}
            jpy = load_json(_hist_path("usdjpy"), {}) or {}
            krw_map = {r["d"]: r["v"] for r in krw.get("data", [])}
            jpy_map = {r["d"]: r["v"] for r in jpy.get("data", [])}
            rows = []
            for d in sorted(set(krw_map) & set(jpy_map)):
                if jpy_map[d]:
                    rows.append({"d": d, "v": round(krw_map[d] / jpy_map[d] * 100, cfg["decimals"])})
            doc["data"] = rows
            print(f"    {key}: 원/달러·USD/JPY 교차 계산 {len(rows)}일")
        else:
            try:
                rows = fetch_yahoo_history(cfg["sym"], cfg["decimals"])
            except Exception as e:
                print(f"    · {key} 히스토리 실패: {e}")
                continue
            doc["data"] = rows
            print(f"    {key}: {len(rows)}일 수집")
        if doc["data"]:
            doc["updated"] = doc["data"][-1]["d"]
            save_json(path, doc)


def update_history(trade_date: str, quotes: dict) -> None:
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    for key, cfg in TICKERS.items():
        q = quotes.get(key)
        if not q:
            continue
        path = _hist_path(key)
        doc = load_json(path) or history_skeleton(key)
        doc.setdefault("data", [])

        if not doc["data"]:
            # 아직 히스토리가 없으면 백필 후 이어서 기록
            backfill_history([key])
            doc = load_json(path) or history_skeleton(key)

        if q["_suspect"]:
            print(f"    ⏭️ {key}: 검증 실패로 히스토리 기록 건너뜀")
            continue

        raw = round(q["_raw"], cfg["decimals"])
        idx = next((i for i, r in enumerate(doc["data"]) if r["d"] == trade_date), None)
        if idx is not None:
            doc["data"][idx]["v"] = raw
        else:
            # 평일 빌드에서 전일과 완전히 같은 값이면 소스 지연을 의심한다.
            # (주말 빌드는 직전 거래일 종가를 그대로 받는 것이 정상이므로 제외)
            weekday = datetime.strptime(trade_date, "%Y-%m-%d").weekday()
            if (weekday < 5 and doc["data"] and cfg["source"] == "yahoo"
                    and doc["data"][-1]["v"] == raw):
                print(f"    ⚠️ {key}: 전일과 동일한 값({raw}) — 히스토리 기록 보류")
                continue
            doc["data"].append({"d": trade_date, "v": raw})
            doc["data"].sort(key=lambda r: r["d"])

        doc["data"] = doc["data"][-2000:]
        doc["updated"] = trade_date
        save_json(path, doc)


# ════════════════════════════════════════════════════════════════
# 3. 뉴스 — KCIF 속보 + 공개 RSS
# ════════════════════════════════════════════════════════════════

class _AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._href = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href", "")
            self._buf = []

    def handle_data(self, data):
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = re.sub(r"\s+", " ", " ".join(self._buf)).strip()
            if text:
                self.anchors.append((self._href, text))
            self._href = None
            self._buf = []


def fetch_kcif(today: datetime) -> dict | None:
    """KCIF 국제금융속보 최신 글 제목/링크. 접속 실패 시 None."""
    patterns = [f"[{today.month}.{today.day}]", f"[{today.month}.{today.day:02d}]"]
    try:
        html = http_get(KCIF_LIST, timeout=15,
                        headers={"Referer": "https://www.kcif.or.kr/"}).decode("utf-8", "replace")
        parser = _AnchorParser()
        parser.feed(html)
        links = [(h, t) for h, t in parser.anchors if re.search(r"reportView\?rpt_no=\d+", h)]
        if not links:
            return None
        target = next(((h, t) for h, t in links if any(p in t for p in patterns)), links[0])
        href, text = target
        title = re.sub(r"\s*\d{1,2}\.\d{2}\s*$", "", text)
        title = re.sub(r"^\s*\|[^|]*\|\s*", "", title).strip()
        url = href if href.startswith("http") else KCIF_BASE + href
        print(f"  KCIF 속보: {title[:50]}")
        return {"title": title, "url": url}
    except Exception as e:
        print(f"  KCIF 속보 접속 실패({type(e).__name__}) — 이번 수집에서는 생략")
        return None


def _parse_rss(xml_text: str) -> list[dict]:
    items: list[dict] = []
    root = ET.fromstring(xml_text)
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        pub = (node.findtext("pubDate") or "").strip()
        source = (node.findtext("source") or "").strip()
        if not title or not link:
            continue
        published = None
        if pub:
            try:
                published = parsedate_to_datetime(pub)
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
            except Exception:
                published = None
        # 구글뉴스 제목의 " - 출처" 접미사 제거 (중복 표기 대비 최대 2회)
        for _ in range(2):
            if source and title.endswith(f" - {source}"):
                title = title[: -(len(source) + 3)].strip()
        items.append({"title": title, "link": link, "source": source, "published": published})
    return items


def _norm_title(t: str) -> str:
    return re.sub(r"[\s\W_]+", "", t).lower()


def fetch_news(limit: int = 10) -> tuple[list[dict], list[dict]]:
    """공개 RSS에서 뉴스를 모은다. (뉴스 목록, 소스별 상태) 반환."""
    collected: list[dict] = []
    status: list[dict] = []

    for src in RSS_SOURCES:
        try:
            xml_text = http_get(src["url"], timeout=15).decode("utf-8", "replace")
            rows = _parse_rss(xml_text)
            now = now_kst()
            # 3일 이전 기사와 시차 오류로 미래로 찍힌 기사는 제외
            rows = [r for r in rows if not r["published"] or
                    timedelta(hours=-2) < (now - r["published"].astimezone(KST)) < timedelta(days=3)]
            rows = [r for r in rows if (r["source"] or src["name"]) not in EXCLUDED_SOURCES]
            rows = [r for r in rows if not any(k in r["title"] for k in NEGATIVE_KEYWORDS)]
            rows = rows[: src["limit"]]
            for r in rows:
                r["source"] = r["source"] or src["name"]
                r["feed"] = src["name"]
                collected.append(r)
            status.append({"name": src["name"], "ok": True, "count": len(rows)})
            print(f"  뉴스 {src['name']}: {len(rows)}건")
        except Exception as e:
            status.append({"name": src["name"], "ok": False, "count": 0, "error": type(e).__name__})
            print(f"  뉴스 {src['name']}: 실패({type(e).__name__})")

    # 중복 제거 + 최신순
    seen: set[str] = set()
    unique: list[dict] = []
    for r in sorted(collected, key=lambda x: x["published"] or datetime.min.replace(tzinfo=timezone.utc),
                    reverse=True):
        key = _norm_title(r["title"])
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(r)

    out = []
    for r in unique[:limit]:
        out.append({
            "title": r["title"],
            "link": r["link"],
            "source": r["source"],
            "published": r["published"].astimezone(KST).isoformat() if r["published"] else "",
        })
    return out, status


# ════════════════════════════════════════════════════════════════
# 4. AI 분석 (선택 — 키가 있을 때만)
# ════════════════════════════════════════════════════════════════

AI_SYSTEM = (
    "당신은 한국어로 쓰는 시장 브리핑 작성자입니다. 제공된 시세와 뉴스만 근거로, "
    "과장 없이 담백하게 오늘 시장의 흐름과 체크포인트를 정리합니다. "
    "특정 종목의 매수·매도를 권하지 않고, 투자 권유가 아님을 전제로 씁니다."
)


def _ai_provider() -> tuple[str, str, str] | None:
    """(provider, model, api_key) — 설정된 키가 없으면 None."""
    forced = os.getenv("AI_PROVIDER", "").strip().lower()
    gemini, openai_key, anthropic_key = (os.getenv("GEMINI_API_KEY", "").strip(),
                                         os.getenv("OPENAI_API_KEY", "").strip(),
                                         os.getenv("ANTHROPIC_API_KEY", "").strip())
    model = os.getenv("AI_MODEL", "").strip()

    if forced == "gemini" or (not forced and gemini):
        key = gemini or os.getenv("AI_API_KEY", "").strip()
        return ("gemini", model or "gemini-2.5-flash", key) if key else None
    if forced == "openai" or (not forced and openai_key):
        return ("openai", model or "gpt-4o-mini", openai_key) if openai_key else None
    if forced == "anthropic" or (not forced and anthropic_key):
        return ("anthropic", model or "claude-sonnet-4-5", anthropic_key) if anthropic_key else None
    return None


def _prompt(quotes: dict, headlines: list[str], kcif_title: str) -> str:
    lines = []
    for g in GROUPS:
        lines.append(f"[{g['label']}]")
        for k in g["items"]:
            q = quotes.get(k)
            if not q or q.get("_suspect"):
                continue
            lines.append(f"- {TICKERS[k]['label']}: {q['value']} ({q['change']})")
    news = "\n".join(f"- {h}" for h in headlines[:8]) or "- (수집된 뉴스 없음)"
    kcif = f"\nKCIF 속보: {kcif_title}" if kcif_title else ""
    snapshot = "\n".join(lines)
    return (
        f"오늘의 시세:\n{snapshot}{kcif}\n\n주요 뉴스:\n{news}\n\n"
        "위 자료를 바탕으로 3문단, 공백 포함 500~700자 분량의 '오늘의 시장 코멘트'를 작성하세요. "
        "1문단은 오늘 시장의 핵심 흐름, 2문단은 한국 시장과 환율, 3문단은 앞으로 확인할 이벤트나 변수입니다. "
        "숫자는 제공된 값만 인용하고, 새로운 수치를 만들지 마세요. "
        "소제목이나 목록 없이 문단으로만 쓰고, 마지막에 투자 권유가 아님을 한 문장으로 밝히세요."
    )


def generate_ai(quotes: dict, headlines: list[str], kcif_title: str) -> dict | None:
    cfg = _ai_provider()
    if not cfg:
        print("  AI: API 키 없음 — AI 섹션 생략 (사이트에는 표시되지 않음)")
        return None
    provider, model, key = cfg
    prompt = _prompt(quotes, headlines, kcif_title)
    print(f"  AI 코멘트 생성 중… ({provider}/{model})")
    try:
        if provider == "gemini":
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(key)}")
            data = http_post_json(url, {
                "systemInstruction": {"parts": [{"text": AI_SYSTEM}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.6, "maxOutputTokens": 1500},
            })
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        elif provider == "openai":
            data = http_post_json("https://api.openai.com/v1/chat/completions", {
                "model": model,
                "messages": [{"role": "system", "content": AI_SYSTEM},
                             {"role": "user", "content": prompt}],
                "temperature": 0.6,
            }, headers={"Authorization": f"Bearer {key}"})
            text = data["choices"][0]["message"]["content"]
        else:
            data = http_post_json("https://api.anthropic.com/v1/messages", {
                "model": model,
                "max_tokens": 1500,
                "system": AI_SYSTEM,
                "messages": [{"role": "user", "content": prompt}],
            }, headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
            text = "".join(part.get("text", "") for part in data["content"])

        text = (text or "").strip()
        if not text:
            return None
        return {"provider": provider, "model": model,
                "generated_at": now_kst().strftime("%Y-%m-%d %H:%M KST"),
                "text": text}
    except Exception as e:
        # 오류 문구를 사이트에 남기지 않는다 — 로그만 남기고 섹션 생략
        print(f"  AI: 생성 실패({type(e).__name__}) — AI 섹션 생략")
        return None


# ════════════════════════════════════════════════════════════════
# 5. 데이터 파일 생성
# ════════════════════════════════════════════════════════════════

def clean_quotes(quotes: dict) -> dict:
    out = {}
    for k, q in quotes.items():
        item = {"value": q["value"], "change": q["change"]}
        if q.get("_suspect"):
            item["suspect"] = True
        out[k] = item
    return out


def build_summary(quotes: dict, trade_date: str) -> dict:
    groups = []
    for g in GROUPS:
        items = []
        for k in g["items"]:
            q = quotes.get(k)
            if not q:
                continue
            items.append({
                "key": k,
                "label": TICKERS[k]["label"],
                "value": q["value"],
                "change": q["change"],
                "suspect": bool(q.get("_suspect")),
            })
        groups.append({"key": g["key"], "label": g["label"], "icon": g["icon"], "items": items})

    weekday = datetime.strptime(trade_date, "%Y-%m-%d").weekday()
    note = "직전 거래일 종가 기준" if weekday >= 4 else "장 마감 기준"
    return {
        "updated_at": now_kst().strftime("%Y-%m-%d %H:%M KST"),
        "trade_date": trade_date,
        "note": note,
        "groups": groups,
    }


def save_daily_report(trade_date: str, title: str, source_url: str, quotes: dict,
                      news: list[dict], ai: dict | None) -> dict:
    path = DATA_DIR / f"{trade_date}.json"
    existing = load_json(path, {}) or {}

    # KCIF 수집 실패 시 기존 제목/링크를 유지한다(빈 제목으로 덮어쓰지 않음).
    if not title and existing.get("title"):
        title = existing["title"]
        source_url = source_url or existing.get("source_url", "")

    payload = dict(existing)
    payload.update({
        "date": trade_date,
        "title": title or f"{trade_date} 글로벌 시장 브리핑",
        "source_url": source_url or existing.get("source_url", ""),
        "market_data": {**existing.get("market_data", {}), **clean_quotes(quotes)},
    })
    if news:
        payload["news"] = news
    if ai:
        payload["ai"] = ai
    save_json(path, payload)
    print(f"  {path.name} 저장")
    return payload


def update_reports_index(trade_date: str, title: str, quotes: dict, has_ai: bool) -> None:
    path = DATA_DIR / "reports.json"
    data = load_json(path, {"updated_at": "", "total": 0, "reports": []})
    reports = data.get("reports", [])

    entry = {
        "date": trade_date,
        "title": title,
        "has_ai": has_ai,
        "market_data": clean_quotes(quotes),
    }
    idx = next((i for i, r in enumerate(reports) if r["date"] == trade_date), None)
    if idx is not None:
        reports[idx] = entry
    else:
        reports.insert(0, entry)
    reports.sort(key=lambda r: r["date"], reverse=True)

    data.update({"updated_at": now_kst().strftime("%Y-%m-%d %H:%M KST"),
                 "total": len(reports), "reports": reports})
    save_json(path, data)
    print(f"  reports.json 갱신 (총 {len(reports)}일)")


def update_summary_file(quotes: dict, trade_date: str) -> None:
    save_json(DATA_DIR / "summary.json", build_summary(quotes, trade_date))
    print("  summary.json 갱신")


def update_news_file(news: list[dict], kcif: dict | None, status: list[dict]) -> None:
    save_json(DATA_DIR / "news.json", {
        "updated_at": now_kst().strftime("%Y-%m-%d %H:%M KST"),
        "kcif": kcif,
        "items": news,
        "source_status": status,
    })
    print(f"  news.json 갱신 ({len(news)}건)")


# ════════════════════════════════════════════════════════════════
# 6. 배포 (선택)
# ════════════════════════════════════════════════════════════════

def git_deploy(trade_date: str) -> bool:
    def run(cmd):
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"  git 오류: {r.stderr.strip()[:200]}")
        return r.returncode == 0

    print("  git push 중…")
    ok = (run(["git", "add", "public/data/"])
          and run(["git", "commit", "-m", f"data: {trade_date} 시장 브리핑 업데이트"])
          and run(["git", "push"]))
    print("  ✅ 배포 완료" if ok else "  ⚠️ git push 실패 — 로컬 데이터는 저장됨")
    return ok


# ════════════════════════════════════════════════════════════════
# 메인
# ════════════════════════════════════════════════════════════════

def main() -> int:
    ap = argparse.ArgumentParser(description="마켓레이더 v2 데이터 빌드")
    ap.add_argument("date", nargs="?", default="", help="강제 지정 날짜 YYYY-MM-DD")
    ap.add_argument("--no-ai", action="store_true", help="AI 분석 생략")
    ap.add_argument("--snapshot-only", action="store_true", help="요약/뉴스만 갱신")
    ap.add_argument("--news-only", action="store_true", help="뉴스 소스 테스트만")
    ap.add_argument("--backfill-history", action="store_true", help="없는 히스토리 5년치 생성")
    ap.add_argument("--deploy", action="store_true", help="git commit/push 까지 수행")
    ap.add_argument("--skip-history", action="store_true", help="히스토리 갱신 생략")
    args = ap.parse_args()

    now = now_kst()
    trade_date = args.date or now.strftime("%Y-%m-%d")

    if args.news_only:
        print("[뉴스 소스 테스트]")
        kcif = fetch_kcif(now)
        news, status = fetch_news()
        print("\n수집 결과")
        print(f"  KCIF 속보: {'성공 — ' + kcif['title'][:50] if kcif else '실패/생략'}")
        for s in status:
            print(f"  {s['name']}: {'성공' if s['ok'] else '실패'} {s['count']}건")
        print(f"  최종 기사: {len(news)}건")
        for n in news[:6]:
            print(f"   - [{n['source']}] {n['title'][:60]}")
        return 0 if news else 1

    print(f"\n{'=' * 56}\n마켓레이더 v2 빌드: {trade_date} {now.strftime('%H:%M')} KST\n{'=' * 56}")

    # 일요일은 새로 마감된 거래일이 없어 건너뛴다(토요일은 금요일 마감분을 담당).
    if not args.date and now.weekday() == 6 and not args.backfill_history:
        print("  일요일 — 신규 거래일이 없어 건너뜁니다.")
        return 0

    print("\n[1/5] 뉴스 수집")
    kcif = fetch_kcif(now)
    news, status = fetch_news()

    print("\n[2/5] 시세 수집")
    quotes = fetch_quotes()
    if not quotes:
        print("  ❌ 시세 수집 실패 — 중단")
        return 1

    print("\n[3/5] 히스토리")
    if args.backfill_history:
        backfill_history()
    elif args.skip_history:
        print("  생략")
    if not args.skip_history:
        update_history(trade_date, quotes)

    print("\n[4/5] AI 분석")
    ai = None if args.no_ai else generate_ai(
        quotes, [n["title"] for n in news], kcif["title"] if kcif else "")

    print("\n[5/5] 데이터 파일 저장")
    if not args.snapshot_only:
        title = kcif["title"] if kcif else ""
        source_url = kcif["url"] if kcif else ""
        save_daily_report(trade_date, title, source_url, quotes, news, ai)
        update_reports_index(trade_date, title or f"{trade_date} 글로벌 시장 브리핑",
                             quotes, bool(ai))
    update_summary_file(quotes, trade_date)
    update_news_file(news, kcif, status)

    # 로컬에서는 --deploy를 줘야 배포하고, CI(GitHub Actions)에서는 항상 배포한다.
    in_ci = (os.getenv("GITHUB_ACTIONS", "").lower() == "true"
             or os.getenv("CI", "").lower() == "true")
    if args.deploy or in_ci:
        print("\n[배포]")
        git_deploy(trade_date)

    print(f"\n✅ 완료: {now_kst().strftime('%H:%M:%S')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
