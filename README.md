# 마켓레이더 v2 — 무료 통합 시장 대시보드

기존 `market-radar`(1세대 웹사이트)와 텔레그램 봇의 글로벌 시장 브리핑 레이아웃을 하나로 합친
**1단계 무료 통합 웹사이트**입니다. 프리미엄 구독 유도, 블러 처리, API 크레딧 오류 문구 없이
매일 갱신되는 시세·차트·뉴스·일별 브리핑을 한 화면에서 보여줍니다.

- 대상 디렉터리: `market-radar-v2/`
- 정적 사이트 루트: `public/`
- 데이터 갱신 스크립트: `daily_build.py` (표준 라이브러리만 사용)

## 화면 구성

| 영역 | 내용 |
| --- | --- |
| 상단 요약 | 미국(S&P 500·나스닥·다우존스·VIX·달러인덱스·미국 10년물·USD/JPY) / 한국(KOSPI·KOSDAQ·원/달러·원/엔 100엔) / 자산(금·WTI·비트코인) |
| 시장 차트 | 14개 지표 × 5년 시계열(Chart.js), 1M·YTD·1Y·5Y·전체 기간, 기간 고가/저가/수익률 |
| 주요 뉴스 | KCIF 국제금융속보(접속 가능 시) + 연합뉴스 마켓 RSS + 구글뉴스 주제 검색 |
| 일별 브리핑 | 2026-05-30 ~ 133일치. 날짜별 상세(시장 지표 + AI 분석 + 그날의 뉴스) |
| AI 분석 | **선택 사항**. API 키가 있을 때만 생성·표시되고, 없거나 실패하면 섹션 자체가 사라집니다 |

## 실행

```bash
cd market-radar-v2

# 1) 데이터 수집 + 파일 생성 (AI 키 없으면 AI 섹션 생략)
python3 daily_build.py

# 2) 로컬 확인
cd public && python3 -m http.server 8765
# → http://localhost:8765
```

### 자주 쓰는 옵션

```bash
python3 daily_build.py --no-ai              # AI 생략
python3 daily_build.py --snapshot-only      # 상단 요약/뉴스만 갱신 (일별 리포트는 유지)
python3 daily_build.py --news-only          # 뉴스 소스 동작만 점검
python3 daily_build.py --backfill-history   # 없는 지표의 5년 히스토리 생성
python3 daily_build.py --date 2026-11-27    # 날짜 지정 (놓친 날 보충)
python3 daily_build.py --deploy             # git add/commit/push (기본 비활성)
```

## AI 분석 붙이기 (선택)

환경변수 하나만 넣으면 `daily_build.py`가 자동으로 코멘트를 생성해 `YYYY-MM-DD.json`의 `ai` 필드에 저장합니다.
사이트는 이 필드가 있을 때만 "AI 분석" 카드를 보여줍니다.

```bash
export GEMINI_API_KEY="..."        # 기본 모델 gemini-2.5-flash
export OPENAI_API_KEY="..."        # 기본 모델 gpt-4o-mini
export ANTHROPIC_API_KEY="..."     # 기본 모델 claude-sonnet-4-5

# 모델/제공자 직접 지정
export AI_PROVIDER=gemini
export AI_MODEL=gemini-2.5-pro
```

- 호출 실패·키 없음·빈 응답이면 AI 섹션을 **만들지 않습니다**. 사이트에 오류 문구가 남지 않습니다.
- 프롬프트에는 공개 시세와 뉴스만 들어가며, 사용자 개인정보는 전송하지 않습니다.

## 데이터 파일

```
public/data/
  summary.json          상단 요약 (그룹·종목별 현재값/등락률, 갱신시각)
  news.json             주요 뉴스 + KCIF 속보 + 소스별 수집 상태
  reports.json          일별 브리핑 목록 (date, title, has_ai, market_data)
  YYYY-MM-DD.json       일별 브리핑 상세 (market_data, news, ai, 필요 시 bull/bear/quant/buffett)
  historical/*.json     14개 지표 5년 시계열 (d, v)
```

### 가져오기 (1회성)

1세대 저장소의 데이터를 그대로 살리려면:

```bash
python3 tools/import_v1_data.py --src ../tmp/market-radar/public/data
python3 daily_build.py --backfill-history --snapshot-only --no-ai   # 나스닥·다우·비트코인 히스토리 생성
python3 tools/import_v1_data.py --src ../tmp/market-radar/public/data  # 새 히스토리로 과거 날짜 보완
```

- 기존 데이터의 `⚠️ 분석 생성 실패: ...` 문구와 프리미엄 전용 필드(`percentiles`)는 제거합니다.
- 오류가 아닌 과거 AI 분석 65일치는 `bull/bear/quant/buffett`·`synthesis`로 보존됩니다.
- 나스닥·다우존스·비트코인은 과거 날짜에 시세가 없어 히스토리 종가로 보완합니다(`"derived": true`).

## 뉴스 소스

| 소스 | URL | 상태 |
| --- | --- | --- |
| KCIF 국제금융속보 | `kcif.or.kr/front/board/listBoardMsg.do?boardId=73` | 국내망에서 접속. 해외 러너에서는 차단될 수 있어 실패 시 생략 |
| 연합뉴스 마켓 | `yna.co.kr/rss/market.xml` | 안정적 (120건) |
| 구글뉴스 검색 | `news.google.com/rss/search?q=코스피 OR 코스닥` 등 3개 쿼리 | 안정적 |
| ~~매일경제 전체 RSS~~ | `mk.co.kr/rss/30000001/` | 잡기사(사회·연예)가 섞여 제외 |
| ~~WSJ Markets~~ | `feeds.a.dj.com/rss/RSSMarketsMain.xml` | 2025-01 이후 갱신 없음 → 제외 |

## 배포

- Vercel: `vercel.json`의 `outputDirectory: public` (정적 사이트)
- GitHub Actions: `.github/workflows/daily-build.yml` (매일 07:30 KST, `workflow_dispatch` 수동 실행)
  - `GEMINI_API_KEY`(또는 OPENAI/ANTHROPIC) 시크릿은 **선택**
- **주의:** 기존 market-radar 원격 저장소에는 아직 푸시하지 않았습니다.
  시안 확인 후 새 저장소를 만들거나, 기존 저장소에 반영할지 결정한 뒤 배포하세요.

## 검수

검수어는 저장소에 남기지 않습니다. `.forbidden` 파일(한 줄에 하나, git 제외)이나
`FORBIDDEN_TERMS` 환경변수로 넣고 실행하세요.

```bash
FORBIDDEN_TERMS="단어1,단어2" python3 tools/check_forbidden.py
# → 금지어 0건 — 검사 1개 경로, 검수어 N개
```

```bash
# PC/모바일 렌더링 검증 (Playwright, public/ 자동 서빙)
python3 tools/check_render.py
```

`tools/check_render.py`는 1440×900·390×844에서 콘솔 오류, 가로 넘침(px), 스크린샷을 확인합니다.
결과는 `preview-pc.png`, `preview-mobile.png`, `preview-detail-mobile.png`로 저장됩니다.
