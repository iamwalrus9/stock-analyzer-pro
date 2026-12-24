import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from home_ui import performance_examples, holding_examples
from research_sample import sample_rows
from search_history import mark_visit

class LandingPage(unittest.TestCase):
    def test_saved_examples_are_not_best_only(self):
        d=performance_examples()
        self.assertEqual(len(d),4)
        self.assertEqual(set(d.days),{504,756})
        self.assertEqual(set(d.market),{"KR","US"})
        self.assertTrue((d[d.days.eq(504)].cagr>d[d.days.eq(504)].benchmark_cagr).all())
        self.assertTrue((d[d.days.eq(756)].cagr<d[d.days.eq(756)].benchmark_cagr).all())
        self.assertAlmostEqual(d.query('market=="KR" and days==504').iloc[0].cagr,14.533)

    def test_holding_examples_all_horizons(self):
        d=holding_examples()
        self.assertEqual(d.days.tolist(),[252,504,756])
        self.assertEqual(d.trades.tolist(),[368,233,162])
        self.assertEqual(d.wins.tolist(),[231,167,113])
        self.assertEqual(d.companies.tolist(),[81,81,81])
        self.assertEqual(d.avg.round(1).tolist(),[32.8,83.8,90.4])

    def test_sample_reconciles_to_landing_cards(self):
        rows=sample_rows()
        self.assertEqual(len(rows),243)
        self.assertEqual(rows.groupby("days").code.nunique().tolist(),[81,81,81])
        self.assertEqual(rows.groupby("days").trades.sum().tolist(),[368,233,162])
        self.assertIn("035900",rows.code.tolist())
        self.assertIn("ADBE",rows.code.tolist())

    @patch("accounts.provider_ready",return_value=False)
    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("refresh.job_status",return_value={})
    @patch("markets.quote",side_effect=ValueError)
    @patch("markets.enterprise",side_effect=ValueError)
    @patch("markets.supplement",side_effect=ValueError)
    def test_home_is_fast_and_navigation_distinct(self,*mocks):
        a=AppTest.from_file("app.py",default_timeout=30).run()
        self.assertFalse(a.exception)
        self.assertEqual(a.segmented_control(key="view").value,4)
        self.assertIsNone(a.selectbox(key="company").value)
        self.assertEqual(len(a.table),0)
        cards=next(x.value for x in a.markdown if "msq-return-grid" in x.value and "msq-return-card" in x.value and "+32.8%" in x.value)
        self.assertIn("+83.8%",cards)
        self.assertNotIn("+90.4%",cards)
        self.assertEqual(cards.count('class="msq-return-card"'),2)
        captions=[x.value for x in a.caption]
        self.assertIn("과거 A전략 · 81종목 · 2026-12-24 · 편도 비용 0.15%",captions)
        self.assertTrue(any("완료 거래 평균" in c and "3,000억 원 기준" in c and "표본 편향" in c and "실제 투자·가치선 수익률이 아닙니다" in c for c in captions))
        self.assertFalse(any("SPY" in c or "10년 가격 신호 연구" in c for c in captions))
        self.assertTrue(any(h.value=="전략 평균 수익률" for h in a.subheader))
        self.assertFalse(any("bound method" in text or "dtype:" in text for text in captions))
        for call in mocks[0:3]+mocks[4:6]:
            call.assert_not_called()
        for language in ("English","Tiếng Việt","한국어"):
            a.selectbox(key="language").select(language).run()
            self.assertFalse(a.exception)
            self.assertFalse(any("bound method" in x.value for x in a.caption))
        a.selectbox(key="company").select("035420").run()
        self.assertEqual(a.segmented_control(key="view").value,0)
        self.assertTrue(a.session_state["_history_event"])
        event=a.session_state["_history_event"]
        for page in (1,3):
            a.segmented_control(key="view").set_value(page).run()
            self.assertFalse(a.exception)
            self.assertFalse(any(w.key=="company" for w in a.selectbox))
        a.segmented_control(key="view").set_value(0).run()
        self.assertEqual(a.selectbox(key="company").value,"035420")
        self.assertFalse(a.exception)
        a.segmented_control(key="view").set_value(4).run()
        self.assertEqual(a.session_state["_history_event"],event)
        a.button(key="home_research").click().run()
        self.assertEqual(a.segmented_control(key="view").value,2)
        self.assertEqual(a.radio(key="backtest_view").value,"batch")
        self.assertFalse(a.exception)
        self.assertTrue(any("전체 전략 연구" in h.value for h in a.subheader))
        captions=[x.value for x in a.caption]
        self.assertTrue(any(x.startswith("2026-12-24 · ") for x in captions))
        self.assertFalse(any("bound method" in text or "dtype:" in text for text in captions))
