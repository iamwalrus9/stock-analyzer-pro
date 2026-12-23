# MyStockQuant v16

Python 3.10+ 환경에서 다음 명령으로 실행합니다.

`sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
python -m unittest test_dashboard
`

app_v16.py도 같은 화면을 실행합니다. 기존 스캐너와 백테스트는 streamlit run legacy_app.py 로 실행합니다.

financial_data/*.csv의 OpenDART 결산 자료를 종목과 수정 시각별로 캐시합니다. 별도 시세 조회 없이 실행됩니다. 평가 설정은 세션용입니다.

차트는 해당 연도의 양수 영업이익에 가정 배수(기본 10배, 상하 20% 시나리오)를 적용합니다. 실제 거래가격이나 과거 시장 EV가 아닙니다. 비교 EV는 같은 단위의 기업가치를 직접 입력합니다. 할인율 점수는 50 + 100 × (1 − 비교 EV / 추정 EV)를 0~100으로 제한합니다. 미입력 시 해당 항목을 제외하며 유효 비중이 80% 미만이면 종합 점수를 숨깁니다. 기존 quality_engine의 과거 PER 방식은 이 화면에서 사용하지 않습니다.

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
