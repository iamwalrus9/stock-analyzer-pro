# MyStockQuant v16

Python 3.10+ 환경에서 다음 명령으로 실행합니다.

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
python -m unittest discover
node --test test_search_history.mjs backend/retry.test.mjs
```

app_v16.py도 같은 화면을 실행합니다. 새 백테스트는 화면 메뉴에서 실행하며 기존 스캐너 및 추가 연구 도구는 streamlit run legacy_app.py 로 유지합니다.

## 검색 · 표시 · 기술적 연구
- 모든 목록은 시장 코드와 원본 이름으로 검색하며 주요 종목은 한글·영문 별칭도 표시합니다. 전체 종목의 영문/한글 번역 목록은 아직 제공하지 않습니다.
- 최근 분석 기록은 현재 브라우저에 중복 없이 최대 100개 저장합니다. 계정 동기화 대상이 아니며 삭제할 수 있습니다. URL에 기록을 넣지 않습니다.
- 연간 재무표 화면은 조/억 원 또는 십억/백만 달러 단위로 자동 변환하며 우측 상단 단위를 표시합니다. 모델과 원본 CSV는 변환하지 않습니다.
- A/B/C 가격 전략을 각 21/63/126/252 거래일 보유로 최대 10년 검증합니다. 완료 주·월봉, 다음 시가, 편도 비용, 미청산 평가를 적용합니다. 첫 구간의 지표 준비를 위해 최대 약 3년의 추가 가격을 조회합니다. 당시 시점 재무자료가 없으므로 우량주 재무 필터를 과거에 적용하지 않습니다. 상장 이력이 짧으면 실제 구간을 표시합니다.

financial_data/*.csv의 OpenDART 결산 자료를 종목과 수정 시각별로 캐시합니다. 그 외 종목은 Yahoo Finance 연간 자료(6시간 캐시)를 조회하며 총매출 누락 시 영업수익을 사용합니다. 평가 설정은 세션용입니다.

차트는 해당 연도의 양수 영업이익에 가정 배수(기본 10배, 상하 20% 시나리오)를 적용합니다. 실제 거래가격이나 과거 시장 EV가 아닙니다. 비교 EV는 같은 단위의 기업가치를 직접 입력합니다. 할인율 점수는 50 + 100 × (1 − 비교 EV / 추정 EV)를 0~100으로 제한합니다. 입력값 0은 자동 EV를 사용합니다. 공통 평가에는 양수 EV와 80% 이상의 품질 가중치가 필요합니다. 기존 quality_engine의 과거 PER 방식은 이 화면에서 사용하지 않습니다.

## 시세 및 종목

- KIND 상장법인과 Nasdaq Trader의 Nasdaq Traded 목록(ETF 및 테스트 제외)을 사용합니다. 미국 목록에 워런트 등도 포함될 수 있고, 일부 종목은 공급자 코드나 통화 차이로 조회가 제한됩니다. KONEX는 NAVER 시세를 우선 사용하며 Yahoo 재무자료가 없을 수 있습니다.
- python refresh_list.py 실행 후 listings.csv.gz를 커밋하면 검색 목록이 갱신됩니다.
- 앱을 열어 두면 시세는 60초, Yahoo enterpriseValue는 300초 캐시 후 다시 조회합니다. 시세는 한국 NAVER 우선, 미국 Yahoo 기준입니다. EV 조회 시각은 데이터 산출 시각과 다릅니다. 거래소 실시간 보장이나 매매용 서비스가 아닙니다.
- Streamlit Community Cloud에서 iamwalrus9/stock-analyzer-pro, v16-redesign, app.py를 지정합니다. 기존 main 앱은 별도로 유지합니다.

## 스크리너 · 랭킹

- 신규 실시간/예약 v3 자료에는 시가총액과 업종을 포함합니다. 최소 3,000억 원(미국은 시점 검증된 USD/KRW 환율 환산), ROE 5%, 영업이익 양수, 일반기업 부채/자본 200% 이하를 검증합니다. 금융업은 일반 EV/영업이익 랭킹과 분리합니다. 기존 v2 예약 피드와 저장본은 호환되지만 해당 자료만으로 통과를 가정하지 않습니다. 필수 자료 미확인 시 참고 순위라는 경고를 표시하며, 공식 관리종목/거래정지/우선주 지정 정보는 완전하게 연동되지 않았습니다. 전체 종목 검증 및 제외 사유를 CSV로 내보낼 수 있습니다. A/B/C 검색은 재무 검증 및 현재 랭킹 조건을 통과한 후보에 한하여 25개씩 가격 데이터를 요청하고 조회·계산 실패 종목만 5개씩 재시도합니다. 가격 이력 부족 또는 오래된 시세는 별도 사유로 표시하며 전체 결과를 CSV로 내려받을 수 있습니다. 과거 v12 실패 278개 종목의 원본 실패 목록을 제공받지 못했으므로 기존 실패 원인을 재구성하지 않습니다.

- 2026-12-23 UTC 기준 screen.csv.gz는 9,788개 코드의 연동 상태, EV/영업이익과 계산한 요인 점수를 저장합니다. TradingView 일괄 응답을 거래소 코드와 대조하고 누락 가격은 NAVER와 Yahoo, 누락 결산과 EV는 Yahoo로 보완했습니다. 시세는 지연·거래정지·이전 종가가 포함됩니다. 가격의 존재가 매매 가능함을 뜻하지 않습니다.
- 랭킹 행 또는 셀을 선택하면 해당 기업 분석으로 이동합니다. 비로그인 시 브라우저에만 저장합니다. 로그인 후 계정 메뉴에서 로컬 목록을 선택적으로 가져올 수 있습니다.
- 접속 및 사용 중 15분 단위로 TradingView 한국·미국 응답을 갱신합니다. 열린 앱은 1분마다 갱신 주기를 확인합니다. 무접속 갱신은 별도 Vercel 예약 함수가 담당합니다. 조회 실패 시 최근 세션 결과, 일일 데이터(48시간 이내), 저장된 검증본 중 최신 자료를 사용합니다. 대체 공급자 자료가 누락된 경우 저장 결과와 달라집니다. 검색 목록 변경 시 screen.csv.gz도 같은 목록으로 다시 만들어야 합니다.
- 결산 매출·영업이익·순이익과 EV, 양수 자본, 7일 이내 가격을 요구합니다. 펀드·워런트·권리·유닛·채권 등은 공급자 유형과 종목명으로 거릅니다. 손실·음수 EV 기업과 비교할 수 없고 금융업 등 업종 차이는 자동 보정하지 않습니다.
- 네 품질 항목은 0~100점 선형 환산입니다. 수익성은 ROE 0~20%와 영업이익률 0~25%의 평균입니다. 성장은 매출 전년비 -10~15%와 순이익 전년비 -10~20%의 평균입니다. 건전성은 부채/자본 2~0배, 안정성은 순이익 전년비 절댓값 100~0% 기준입니다. 품질 유효 비중 80% 이상만 사용합니다. 상세 분석과 랭킹은 ranking.evaluate에서 같은 데이터와 가중치를 사용합니다.
- EV/영업이익을 목표 배수로 나눈 값을 1에서 빼 할인율을 계산합니다. 종합 점수는 품질 네 항목과 할인율 점수의 사용자 가중평균입니다. 동점은 품질, 할인율 내림차순, 코드 오름차순으로 정렬합니다. 수동 입력 EV와 다년 차트는 시나리오 전용이며 공통 점수에 영향을 주지 않습니다.

## 계정과 동기화

로그인 · 계정 만들기에서 새 계정을 생성합니다. 발급된 256비트 임의 키를 비밀번호 관리자에 보관하고 다른 기기에서 동일한 키로 로그인합니다. 키 자체가 계정 접근권입니다. 이메일 연결 전에는 복구가 불가능합니다. 자동 로그인, 기기 간 브라우저 저장소 공유는 지원하지 않습니다. 개인 키는 URL, 로그, Git, 브라우저 로컬 저장소에 넣지 않습니다. 로그인 세션에서만 유지하며 공용 기기에서는 로그아웃합니다.

서버는 키 해시로 비공개 Vercel Blob 문서를 조회합니다. 관심종목(최대 1,000개), 가중치 5개, 목표 배수만 저장합니다. 변경 시 저장하고 다른 기기의 변경은 60초 간격으로 확인합니다. 충돌 시 최근 버전을 불러온 후 다시 수정합니다. 게스트 목록을 가져와도 원래 브라우저 목록은 유지됩니다.

## 무접속 갱신 운영

backend/는 mystockquant-v16-sync Vercel 배포 소스입니다. Node.js, private Blob 연결, 프로덕션 CRON_SECRET이 필요합니다. backend/vercel.json의 UTC 22:10 일정은 Hobby 기준 한국 시간 오전 7시대 매일 한 번 실행됩니다. 앱 접속이나 개인 PC 실행이 필요 없습니다. 양 시장 검증 통과 시에만 원본과 정규화 자료를 교체합니다. 비공개 원본에는 조회 가능한 가격, 결산·분기 지표와 EV가 포함되며 미제공 코드는 빈 행으로 보존합니다. 공개 피드는 공통 모델용 상대값만 제공합니다. 자동 갱신 대상은 등록된 종목 데이터입니다. 상장 목록 교체 시 backend/codes.js도 다시 생성해 배포해야 합니다.

### 예약 실행 판정 및 장애 대응

GET /api/daily?status=1은 최근 성공한 저장 시각(lastSuccess), 예약 성공 시각(lastScheduledSuccess), 최근 상태, 시도 횟수를 반환합니다. 기존 스냅샷을 읽거나 수동 갱신하는 것만으로 예약 성공이 기록되지 않습니다. CRON_SECRET 인증과 Vercel cron 사용자 에이전트를 함께 확인합니다. 예약 갱신은 2초, 8초 후에 재시도하며 최대 3회입니다. 사용자 접속 중 일괄 조회는 1초, 3초 후에 재시도합니다. 마지막 성공 데이터와 실행 시각은 실패 시 유지됩니다. backend/retry.test.mjs는 node --test로 검증합니다.

### Google 로그인 및 이메일 복구 연결

Firebase Authentication 무료 프로젝트의 웹 앱에서 Google 및 이메일 링크 로그인을 활성화하고 mystockquant-v16-sync.vercel.app을 승인 도메인에 추가합니다. Vercel 프로덕션 환경의 FIREBASE_PROJECT_ID와 FIREBASE_API_KEY를 해당 Firebase 웹 앱 설정으로 지정하고 서버를 재배포합니다. 인증 제공자가 준비되지 않으면 기존 키 로그인만 활성화됩니다. SESSION_SECRET은 계정 세션 전용이며 CRON_SECRET과 분리합니다.

개인 키 사용자는 분실 전에 키 로그인 후 계정 메뉴에서 인증 이메일을 연결합니다. 인증 창에서 Google 또는 이메일 링크로 확인한 뒤 이메일과 5분 이내 일회용 코드를 앱에 입력합니다. 연결되지 않은 주소로 기존 계정을 복구할 수 없습니다. 인증 성공 시 12시간 세션을 발급하며 기존 개인 키는 노출하지 않습니다.

## 이전 버전 사용법 (legacy_app.py)

# MyStockQuant 3.0

기존 2.0 대시보드와 백테스트를 유지하면서 **한미 주식 100종목 스캐너와 랭킹**을 추가했습니다.

## 설치/배포

GitHub 저장소의 루트에 `legacy_app.py`, `scanner.py`, `requirements.txt`, `README.md` 네 파일을 업로드하고 Commit changes를 누릅니다. Streamlit Cloud의 Main file path는 `legacy_app.py`입니다.

## 사용

1. 웹앱에서 `🏆 한미 종목 랭킹` 탭을 엽니다.
2. 미국 50/한국 50/한미 100종목을 선택합니다.
3. `전체 종목 스캔 시작` 버튼을 누릅니다. Yahoo Finance의 요청 제한 시 일부 또는 전체 데이터가 실패할 수 있습니다.
4. 현재 신호 종목, 근접 종목, 과거 신호 발생 횟수, 백테스트 완료 거래 및 실패 종목을 확인합니다.
5. 전략 조건을 바꾸면 다시 스캔해야 합니다.

**주의:** 순위 점수는 현재 조건 충족 정도에 대한 설명용 휴리스틱입니다. 미래 수익률 예측이나 투자 추천이 아닙니다. 고정 종목 목록은 생존자 편향이 있으므로 후속 단계에서 당시 시점의 구성 종목으로 재검증해야 합니다.


### v16.5 — Three-track research lab
- Fixed baseline signals retained. Experimental short rules add previous-session
  market ETF MA200 regime, with optional ≥1.2× previous 20-day median volume.
  Long/medium alternatives: A with market regime, A with MA50 confirmation
  within 20 sessions, D (52-week drawdown recovery) and E (rising MA200 breakout).
  D/E are separate experiments, not A/B/C's stochastic gate.
- Net per-trade returns compared with the adjusted-open entry/exit return
  of the relevant market proxy (SPY / KODEX 200), using the same fee.
  Benchmark matches unavailable on exact dates are omitted and coverage is reported.
- Earlier six years and recent four years are disjoint windows, with separate
  cash starts and only completed trades counted. These are historical checks,
  not untouched out-of-sample validation. Today's candidate list still introduces
  survivorship/selection bias and does not contain point-in-time financials.
- Aggregate ranks require ≥20 trades and ≥5 active stocks; ETF-excess ranks
  additionally require ≥80% matching trade coverage. Individual stock ranks require
  ≥20 trades. The derived aggregate CSV snapshot is fixed to its labeled date,
  candidates and costs; current filters do not modify it. No raw vendor prices
  are committed to the repository.

### v16.6 — Portfolio and downside-risk lab
- Compare baseline time exits with predeclared fixed and trailing stops (short
  5/10%, medium/long 15/25% fixed and 20% trailing) and MA200 downward crosses.
  A trigger is observed at the completed close and filled at the next available
  open; gaps can exceed the stop. No same-close or assumed intraday stop fill.
- Independently funded sleeves start with equal capital per eligible stock,
  including sleeves with no signals. No rebalancing, leverage, interest, FX,
  taxes, or impact/slippage beyond the stated transaction fee. Daily market
  value and idle cash form the portfolio curve; KR and US are never pooled.
- Static initial strategy allocations of 100%, 70%, 50% are compared to the
  same initial capital allocation in the local ETF and in passive buy-and-hold
  of the identical eligible candidate stocks. The remainder stays uninvested.
  Passive and strategy valuation both include estimated liquidation fees.
- Portfolio CAGR, MDD, Calmar, exposure, number of completed trades and wins,
  changes vs time-only exit, ETF excess and same-stock passive excess are
  distinct measures. Trade averages are not portfolio returns.
- Full ten years, disjoint earlier six and recent four years remain exploratory
  for today's screened candidates, not point-in-time or independent validation.
  Derived snapshots include market-specific coverage, date and fees, never raw
  vendor prices. Single-stock exit comparisons reuse existing downloaded prices.

### v16.7 — Point-in-time input integrity
- Historical eligibility accepts two dated CSVs: daily security status/cap
  snapshots (including exact local-market session and decision timestamp), and
  fiscal observations with filing/revision availability time. All timestamps
  must include an explicit UTC offset; source and identity required.
- Select the latest daily record known at the decision, then the newest fiscal
  period known at that decision; a late revision of an older fiscal period
  cannot override a more recent one. Missing days and future-only observations
  fail closed. Conflicting simultaneous revisions are rejected.
- Apply KRW 300bn market-cap, ROE ≥5%, debt/equity 0–200%, operating profit >0,
  common stock, listed/non-managed/non-halted; finance remains separate.
  Historical financial periods older than 550 days are flagged stale.
- Uploaded CSV integrity check is capped at 250k rows per file in the UI.
  It audits eligibility, not portfolio returns, data provenance, completeness
  of delisted names, historical FX attribution or vendor redistribution rights.
  The existing 3 DART annual CSVs have dated receipts but do not establish
  historical cap/status or verified as-filed revision archives. No full
  point-in-time performance is claimed until suitable historical data are supplied.

### v16.9 — MyStockQuant Line, 10-year valuation landing page

- The default valuation page shows the market quote, modeled per-share value,
  and the price discount/premium, followed by the fixed, scroll-friendly
  10-year chart of weekly split-adjusted (not dividend-adjusted) closing prices.
- Modeled price = (annual operating profit × target EV multiple −
  (current EV − current market cap)) / (current market cap / reference quote).
  Market cap, EV and reference quote are from one same-currency source; the
  current capital structure and equivalent equity units remain fixed over all years.
- The past value line is a retrospective annual-fiscal-end scenario, not an
  as-filed historical estimate or a backtest. Missing annual financial periods,
  nonpositive operating income or modeled equity, stale quotes/financials and
  insufficient market-cap data are not fabricated. Financial-sector and excluded
  instruments require a separate model. The chart uses a fixed 10-year window
  even when available data cover fewer years.
- Existing ranking, score, manual EV override, risk and technical backtests are
  unchanged. The per-share price gap and shared EV discount have different denominators.

### v17.0 — Search-first home and bottom navigation

- Default page is a clean search-first home, not a preselected company's quote.
  It provides a bilingual company/ticker search, editable weight explanation and
  saved 10-year Strategy A examples for both KR/US and 24/36-month holds.
  The examples include ETF and identical-stock buy-and-hold benchmarks, MDD,
  completed-trade win rate, sample size and costs. They are fixed retrospective
  research, not valuation-line performance or live forward-validated results.
- Fixed five-item bottom navigation separates Home, Valuation, country Ranking,
  Screener and Backtest. Ranking shows KR or US only, using standard quality 60
  and EV discount 10 thresholds. Screener supports custom market/quality/
  discount thresholds and technical A/B/C scanning; unverified financial data
  do not count as qualified screening candidates.
- Backtest now has separate single-stock and portfolio-research views; saved
  multi-track, risk and point-in-time audit functions remain available.
- Browser-local history retains existing storage key and latest 100 distinct
  stocks. Recent five shortcuts plus full-history dropdown, explicit lookup
  events only. All three interface languages remain. Vietnam exchange data
  are not connected.

### v17.2 — Private operator view, clean public pages

All detailed refresh, scheduled-run and background-save captions are removed
from public pages, and the public UI no longer polls the job-status endpoint.
A plain stale-data warning remains when a failed refresh uses records more than
30 minutes old or their timestamp is missing. Read-only operations view:
append `?ops=1` to the app URL, set a new strong `MSQ_OPS_PASSWORD` (at least
20 characters) in the Streamlit app Secrets or environment, then unlock.
No default password; the unlock expires after 30 minutes. Only an explicit
status request loads diagnostics. Existing backend status endpoint is unchanged;
this update gates the in-app operator display, not the underlying API.

### v17.3 — Compact mobile navigation

Replace the five radio controls with a required, accessible single-select
button group; keep the existing view state for stock links and search history.
The logo and language selector share a compact header. Ranking and Screener
omit the redundant company search widget while preserving the last selected
company for return to Valuation or Backtest.

### v17.4 — Results-first public experience

The home page displays the saved 12/24/36-month completed-trade mean returns,
win rates and sample sizes from the full ten-year Strategy A price-signal
study. All three preset horizons must be present. Results are retrospective
fixed-current-candidate research, not a portfolio CAGR or a verified
MyStockQuant Line holding strategy. The public landing page and valuation
view omit detailed scoring equations; the detailed research view retains
benchmark, drawdown, transaction-cost and sample limitations. The landing
page also discloses the 36-month benchmark shortfall and selection bias.
Next priority: validate actual valuation-line entries using historical
as-of filings, share/capital structure, listing-status and tradable
total-return data. Do not market today's retrospectively reconstructed
valuation line as a historical trading strategy until that validation exists.

### v17.5 — Clear ranking with member access

The landing page retains all three fixed historical completed-trade averages,
not market-relative headline metrics. The original 3,000억 candidate snapshot
is separate from the new threshold; detailed benchmark and risk evidence is
still available in the public saved research view. Live research is for members.

Rankings display explicit ordinal rank, name/code, score, discount and cap in
100m KRW. Guests receive only the default top five rows per country on the
server-rendered page; custom model ranking, size filters, full lists and ranking
exports, screener (including bulk scans and exports), and live portfolio
research require an authenticated server-verified account. Single-stock search
and valuation remain free. This is app-level access control, not a paid-plan
system or protection of the independently available data/API/source code.
Public saved research continues to disclose historical risks and comparisons.

The current and historical financial gate now uses KRW 50bn (500억), preserving
ROE ≥5%, positive operating income, debt/equity 0–200%, exclusions and separate
financial-sector handling. Stocks below KRW 300bn are labeled small-cap. Members
can isolate 50–<300bn and ≥300bn. Old snapshots lacking mandatory fields remain
unverified; past lower-cap rejects are not upgraded without fresh raw inputs.
No hard liquidity filter is claimed: verified 20-session turnover is not yet
in the feed. Do not interpret cap alone as safety or old backtests as validation
of the expanded universe.

### v17.6 — Two concise return cards

Show only the user-requested 12- and 24-month mean closed-trade returns on the
home page. Retain all stored horizons, including 36 months, and market-relative
and downside-risk results in detailed public research. Replace technical
headline prose with a short average-return heading, backtest sample/fee/date,
and a compact disclosure of the former cap threshold, sample bias, exclusions,
and distinction from realized or valuation-line performance. No new performance
calculation or change to the ranking gate.

### v17.7 — Customer / authenticated developer views

Public pages keep simple Favorites and Recent analyses labels, hide empty
lists and storage implementation captions; storage keys, 100-entry history
and account import remain unchanged. Release and sync diagnostics live in
the existing password-gated `?ops=1` view, not the customer page. Account
security/error instructions remain visible when relevant.

The home cards show the historical A strategy mean completed-trade return,
not valuation-line or realized portfolio returns. `research_sample.csv` is
extracted from the original fixed-candidate long/full/A per-stock results:
27 KR + 54 US, 81/121 candidate histories, 252/504/756 trading sessions,
2026-12-24, 15 bp/side. Per-stock results reconcile against the checked-in
aggregate; the full constituent table is available to authenticated members
and operators. Historical candidate selection is not point-in-time and
must not be presented as a valuation-line performance claim.

### v17.8 — Plain-language valuation labels

Korean UI labels use 저평가율 (EV discount percentage) and 저평가 점수
(0–100 valuation score) instead of 할인율 / 가치 여유율. The shared EV
calculation, model weights, ranking, filters, and saved state are unchanged.

### v17.9 — Score cohort / unified ranking

Home uses the fixed 80-point cutoff on the original 2026-12-24 score snapshot
(default weights, target 10×); 26 of 121 candidates meet it and 15 of those
have completed long-price-history research (7 KR, 8 US). Their A-strategy
closed-trade means are 32.0% at 252 sessions (74 trades, 46 wins) and 56.0% at
504 (44 trades, 32 wins). The scores are **not** point-in-time entry scores:
this retrospective selection is biased, not validated evidence of the score
or valuation line's forward performance. The original 81-stock aggregate
is retained in detailed research. `research_scores.csv` preserves all 121
original candidate scores; it is joined by market/code to the actual trades.

Removed the separate screener navigation item; ranking now has member-only
advanced quality, undervaluation, size and minimum-score filters, the A/B/C
signal scan and audit/CSV sections. Guest preview remains fixed to five rows
per market. Existing screening sessions migrate to ranking. No financial
eligibility or scoring formula changes.

### v18.0 — US entry-date score pilot (2016–2026)
The public landing page now uses US point-in-time results only, not the
retrospective 2026 score cohort. Legacy A/B/C and Korean research remain
in the signed-in research area. No completed trades means no return/win
rate, never "0%". Two horizons only, 252/504 trading sessions.

* Source: [SEC companyfacts API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces);
  original 10-K accession, full-year values and previous-year comparatives
  in the same accession. Only filings strictly before decision date.
* Fixed historical sample: 100 names selected by ascending SHA-256 of
  `MSQ-US-2016:` plus original instrument name from the 506 holdings
  in a [2016 S&P 500 tracking fund SEC filing](https://www.sec.gov/Archives/edgar/data/884394/000119312516777823/d235904dn30d.htm) (period 2016-09-30,
  filed 2016-11-28). Frozen names, mapping and exclusions in
  `us_pit_manifest.csv`. Never substitute missing/delisted names.
* Monthly last session decision, next session open entry, exit after
  252/504 sessions at open. No overlapping trades per stock/horizon.
  Adjusted execution price proxy includes dividends and splits; fee 15 bps
  per side, no tax, FX or slippage. Open trades excluded.
* Canonical ranking factors and default weights, operating-profit EV
  target 10x. Estimated market cap uses known shares and split-unit
  normalization; debt and cash from original filings. Fixed US cap
  floor $50m (not historical KRW conversion), ROE >=5%, liabilities/equity
  <=200%, positive operating and net earnings, score >=80, quality >=60,
  estimated undervaluation >=10%. Financials and REITs separate. No
  technical signal in this score-based research. Cutoff 2026-12-24.
* Coverage: 19/100 stocks had at least one calculable month (982 stock-months).
  25 historical issuer mappings missing, 23 price identifiers missing,
  16 financial/REIT exclusions, 9 failed financial gates, 6 incomplete
  financial inputs, 2 missing filings. Zero qualifying months and zero
  closed trades at both horizons. Separate predeclared DIA 30-holder
  pilot (SEC submission 2016-12-15) also has zero trades. These results
  are insufficient evidence of strategy performance, not a 0% return.
* `python build_us_pit.py CACHE OUTPUT` regenerates the derived tables
  from the frozen manifest (cache name `sp100_manifest.csv`, reproducible via
  `prepare_us_pit.py` using the archived fund report, SEC 2016Q3 financial
  statement data `sub.txt` and SEC ticker mapping), SEC
  Companyfacts JSON and historical prices CSV per mapped ticker. Raw
  third-party prices are not distributed here. Historical CIK mappings
  and source availability are incomplete, continuity and delisting/
  halt history not fully verified, only annual reports, enterprise
  value approximate; survivor/data-selection bias remains. This is
  not a full US market or actual portfolio backtest; data rights must
  be verified before commercial distribution.
