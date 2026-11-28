#!/usr/bin/env python3
"""
금지어 검수 — 공개되는 HTML/JS/CSS/데이터에 특정 문자열이 남아 있지 않은지 확인한다.

검수어는 저장소에 쓰지 않는다. 다음 둘 중 하나로 넣는다.
  1) 프로젝트 루트의 `.forbidden` 파일 (한 줄에 하나, .gitignore 에 포함)
  2) FORBIDDEN_TERMS 환경변수 ("단어1,단어2,...")

사용법:
  FORBIDDEN_TERMS="단어1,단어2" python3 tools/check_forbidden.py
  python3 tools/check_forbidden.py --path public
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_EXT = {".html", ".js", ".css", ".json", ".svg", ".md", ".txt"}
SKIP_DIRS = {"node_modules", ".git", "vendor"}


def load_terms() -> list[str]:
    raw = os.getenv("FORBIDDEN_TERMS", "")
    terms = [t.strip() for t in raw.split(",") if t.strip()]
    local = ROOT / ".forbidden"
    if local.exists():
        terms += [line.strip() for line in local.read_text(encoding="utf-8").splitlines()
                  if line.strip() and not line.startswith("#")]
    # 중복 제거 (대소문자 무시)
    seen, out = set(), []
    for term in terms:
        key = term.lower()
        if key not in seen:
            seen.add(key)
            out.append(term)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", action="append", default=[],
                    help="검사할 경로 (기본: public)")
    args = ap.parse_args()

    terms = load_terms()
    if not terms:
        print("검수어가 없습니다. .forbidden 파일 또는 FORBIDDEN_TERMS 환경변수를 설정하세요.")
        return 2

    targets = [ROOT / p for p in (args.path or ["public"])]
    hits: list[tuple[Path, int, str]] = []

    for base in targets:
        if not base.exists():
            continue
        files = [base] if base.is_file() else base.rglob("*")
        for path in files:
            if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
                continue
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            lowered = text.lower()
            for term in terms:
                if term.lower() in lowered:
                    hits.append((path.relative_to(ROOT), lowered.count(term.lower()), term))

    if not hits:
        print(f"금지어 0건 — 검사 {len(targets)}개 경로, 검수어 {len(terms)}개")
        return 0

    print(f"금지어 발견 {len(hits)}건")
    for path, count, term in hits:
        print(f"  {path}  ×{count}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
