#!/usr/bin/env python3
"""
1세대 market-radar 데이터를 v2 로 가져오는 1회성 마이그레이션.

- public/data/historical/*.json 복사 (5년 시계열)
- public/data/YYYY-MM-DD.json 정리
    · '⚠️ 분석 생성 실패' 같은 오류 문자열 제거
    · 프리미엄 전용 필드(percentiles 등) 제거
    · 나스닥·다우존스·비트코인 시세가 없던 날은 히스토리 종가로 보완
- reports.json 재생성 (133일)

사용법:
  python tools/import_v1_data.py [--src ../tmp/market-radar/public/data]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date as date_cls
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from daily_build import TICKERS, fmt_value  # noqa: E402

PERSONA_KEYS = ["bull", "bear", "quant", "buffett"]
DEFAULT_SRC = ROOT.parent / "tmp" / "market-radar" / "public" / "data"
EXTRA_KEYS = ["nasdaq", "dow", "btc"]


def is_error_text(text) -> bool:
    return not isinstance(text, str) or not text.strip() or text.lstrip().startswith("⚠️")


def load_history(dst: Path, key: str) -> list[dict]:
    path = dst / "historical" / f"{key}.json"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("data", [])
    except Exception:
        return []


def nearest_value(rows: list[dict], day: str, max_gap_days: int = 5):
    """day 이하의 가장 가까운 종가와 그 직전 값을 반환 (미국장 날짜 시차 보정 포함)."""
    lo, hi = 0, len(rows) - 1
    idx = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if rows[mid]["d"] <= day:
            idx = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if idx is None:
        return None
    try:
        gap = (date_cls.fromisoformat(day) - date_cls.fromisoformat(rows[idx]["d"])).days
    except Exception:
        return None
    if gap > max_gap_days:
        return None
    prev = rows[idx - 1]["v"] if idx > 0 else rows[idx]["v"]
    return rows[idx]["v"], prev


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    args = ap.parse_args()

    src = Path(args.src)
    dst = ROOT / "public" / "data"
    if not src.exists():
        print(f"원본 데이터 없음: {src}")
        return 1
    dst.mkdir(parents=True, exist_ok=True)

    # 1) 히스토리 복사 (현재 사이트가 쓰는 14개 지표만)
    (dst / "historical").mkdir(exist_ok=True)
    for p in sorted((src / "historical").glob("*.json")):
        if p.stem not in TICKERS:
            continue
        shutil.copy2(p, dst / "historical" / p.name)
    stale = dst / "historical" / "eurusd.json"
    if stale.exists():
        stale.unlink()
    print(f"히스토리: {len(list((dst / 'historical').glob('*.json')))}개")

    histories = {k: load_history(dst, k) for k in EXTRA_KEYS}

    # 2) 일별 리포트 정리
    files = sorted(src.glob("20*.json"))
    reports = []
    skipped = 0
    for p in files:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if not raw.get("date") or not raw.get("market_data"):
            skipped += 1
            continue

        doc = {
            "date": raw["date"],
            "title": raw.get("title", ""),
            "source_url": raw.get("source_url", ""),
            "market_data": dict(raw["market_data"]),
        }

        # 표기 정리: -0.00% → 0.00%, 범위 밖 지표(EUR/USD) 제거
        doc["market_data"].pop("eurusd", None)
        for q in doc["market_data"].values():
            if isinstance(q, dict) and isinstance(q.get("change"), str) and re.fullmatch(
                    r"-0\.0+%", q["change"]):
                q["change"] = "0.00%"

        # 오류 문자열이 아닌 분석만 남긴다.
        for k in PERSONA_KEYS:
            if k in raw and not is_error_text(raw[k]):
                doc[k] = raw[k]
        if not is_error_text(raw.get("synthesis")):
            doc["synthesis"] = raw["synthesis"]

        # 나스닥·다우존스·비트코인 보완 (히스토리 종가 기준)
        for key in EXTRA_KEYS:
            if key in doc["market_data"] or not histories.get(key):
                continue
            found = nearest_value(histories[key], doc["date"])
            if not found:
                continue
            value, prev = found
            cfg = TICKERS[key]
            pct = (value - prev) / prev * 100 if prev else 0.0
            doc["market_data"][key] = {
                "value": fmt_value(value, cfg["prefix"], cfg["decimals"]),
                "change": f"{'+' if pct >= 0 else ''}{pct:.2f}%",
                "derived": True,
            }

        with open(dst / f"{doc['date']}.json", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)

        reports.append({
            "date": doc["date"],
            "title": doc["title"],
            "has_ai": any(k in doc for k in PERSONA_KEYS) or "synthesis" in doc,
            "market_data": doc["market_data"],
        })

    reports.sort(key=lambda r: r["date"], reverse=True)
    with open(dst / "reports.json", "w", encoding="utf-8") as f:
        json.dump({"updated_at": "", "total": len(reports), "reports": reports},
                  f, ensure_ascii=False, indent=2)

    with_ai = sum(1 for r in reports if r["has_ai"])
    print(f"일별 리포트: {len(reports)}일 (AI 분석 보존 {with_ai}일, 건너뜀 {skipped})")
    print(f"기간: {reports[-1]['date']} ~ {reports[0]['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
