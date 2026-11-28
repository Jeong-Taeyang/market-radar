#!/usr/bin/env python3
"""
렌더링 검증 — PC(1440×900) / 모바일(390×844)

확인 항목
  · 콘솔 오류 / 페이지 오류 0건
  · 가로 넘침 0px (scrollWidth - clientWidth)
  · 홈·상세 화면 스크린샷 저장

사용법:
  python3 tools/check_render.py            # public/ 을 직접 띄워서 검사
  python3 tools/check_render.py --url http://localhost:8765
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"


def serve(directory: Path, port: int) -> ThreadingHTTPServer:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def inspect(page, label: str) -> dict:
    result = page.evaluate("""() => {
      const el = document.documentElement;
      const wide = [];
      document.querySelectorAll('*').forEach((node) => {
        const r = node.getBoundingClientRect();
        if (r.width > 0 && r.right > el.clientWidth + 1) {
          wide.push({tag: node.tagName, cls: node.className && String(node.className).slice(0,60),
                     right: Math.round(r.right)});
        }
      });
      return {
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
        overflow: el.scrollWidth - el.clientWidth,
        offenders: wide.slice(0, 8),
        title: document.title,
      };
    }""")
    result["label"] = label
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="", help="이미 떠 있는 서버 주소 (생략 시 public/ 자동 서빙)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    url = args.url
    if not url:
        serve(PUBLIC, args.port)
        url = f"http://127.0.0.1:{args.port}"

    report = {"url": url, "pages": [], "console_errors": [], "page_errors": []}

    with sync_playwright() as p:
        browser = p.chromium.launch()

        for label, width, height, shot in [
            ("pc", 1440, 900, ROOT / "preview-pc.png"),
            ("mobile", 390, 844, ROOT / "preview-mobile.png"),
        ]:
            context = browser.new_context(viewport={"width": width, "height": height},
                                          device_scale_factor=1)
            page = context.new_page()
            page.on("console", lambda msg, l=label: report["console_errors"].append(
                {"where": l, "type": msg.type, "text": msg.text}) if msg.type == "error" else None)
            page.on("pageerror", lambda err, l=label: report["page_errors"].append(
                {"where": l, "text": str(err)}))

            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(1200)
            report["pages"].append(inspect(page, f"{label}-home"))

            page.screenshot(path=str(shot), full_page=True)

            # 차트 지표 전환 + 상세 화면도 같은 조건으로 확인
            page.click('button.chip[data-key="kospi"]')
            page.wait_for_timeout(600)
            page.click("button.archive-card")
            page.wait_for_timeout(900)
            report["pages"].append(inspect(page, f"{label}-detail"))
            if label == "mobile":
                page.screenshot(path=str(ROOT / "preview-detail-mobile.png"), full_page=True)

            context.close()

        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    ok = (not report["console_errors"] and not report["page_errors"]
          and all(p["overflow"] <= 0 for p in report["pages"]))
    print("\n결과:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
