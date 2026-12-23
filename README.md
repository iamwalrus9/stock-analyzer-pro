# MyStockQuant v16

Python 3.10+ 환경에서 다음 명령으로 실행합니다.

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
python -m unittest test_dashboard
```

app_v16.py도 같은 화면을 실행합니다. 기존 스캐너와 백테스트는 streamlit run legacy_app.py 로 실행합니다.

financial_data/*.csv의 OpenDART 결산 자료를 종목과 수정 시각별로 캐시합니다. 그 외 종목은 Yahoo Finance 연간 자료(6시간 캐시)를 조회하며 총매출 누락 시 영업수익을 사용합니다. 평가 설정은 세션용입니다.

차트는 해당 연도의 양수 영업이익에 가정 배수(기본 10배, 상하 20% 시나리오)를 적용합니다. 실제 거래가격이나 과거 시장 EV가 아닙니다. 비교 EV는 같은 단위의 기업가치를 직접 입력합니다. 할인율 점수는 50 + 100 × (1 − 비교 EV / 추정 EV)를 0~100으로 제한합니다. 입력값 0은 자동 EV를 사용합니다. 양수 EV가 없으면 해당 항목을 제외하며 유효 비중이 80% 미만이면 종합 점수를 숨깁니다. 기존 quality_engine의 과거 PER 방식은 이 화면에서 사용하지 않습니다.

## 시세 및 종목

- KIND 상장법인과 Nasdaq Trader의 Nasdaq Traded 목록(ETF 및 테스트 제외)을 사용합니다. 미국 목록에 워런트 등도 포함될 수 있고, 일부 종목은 공급자 코드나 통화 차이로 조회가 제한됩니다. KONEX는 NAVER 시세를 우선 사용하며 Yahoo 재무자료가 없을 수 있습니다.
- python refresh_list.py 실행 후 listings.csv.gz를 커밋하면 검색 목록이 갱신됩니다.
- 앱을 열어 두면 시세는 60초, Yahoo enterpriseValue는 300초 캐시 후 다시 조회합니다. 시세는 한국 NAVER 우선, 미국 Yahoo 기준입니다. EV 조회 시각은 데이터 산출 시각과 다릅니다. 거래소 실시간 보장이나 매매용 서비스가 아닙니다.
- Streamlit Community Cloud에서 iamwalrus9/stock-analyzer-pro, v16-redesign, app.py를 지정합니다. 기존 main 앱은 별도로 유지합니다.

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
