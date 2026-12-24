import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from home_ui import performance_examples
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
        self.assertEqual(len(a.table),2)
        captions=[x.value for x in a.caption]
        self.assertIn("27종목 · 기준일 2026-12-24 · 편도 비용 0.15%",captions)
        self.assertIn("54종목 · 기준일 2026-12-24 · 편도 비용 0.15%",captions)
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
