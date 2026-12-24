from unittest.mock import patch
import json
import unittest

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from app_v16 import estimates
from quality_engine import weighted_score


class Dashboard(unittest.TestCase):
    def test_model(self):
        values = estimates(pd.Series([1e8, 0, -2, np.nan]), 10)
        self.assertEqual(values[0], 10)
        self.assertTrue(values[1:].isna().all())
        for w in (0, 79, 80, 100):
            score, coverage = weighted_score({"a": 60}, {"a": w, "b": 100-w})
            self.assertEqual(coverage, w/100)
            self.assertEqual(np.isfinite(score), w >= 80)

    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("accounts.provider_ready", return_value=False)
    @patch("refresh.job_status", return_value={"state":"pending"})
    @patch("markets.quote", side_effect=ValueError)
    @patch("markets.enterprise", side_effect=ValueError)
    @patch("markets.supplement", side_effect=ValueError)
    def test_controls(self, *_):
        app = AppTest.from_file("app.py", default_timeout=30).run()
        for language, code in zip(("한국어", "English", "Tiếng Việt"), ("005930", "035420", "120030")):
            app.selectbox(key="language").select(language).run()
            app.selectbox(key="company").select(code).run()
            self.assertFalse(app.exception)
            self.assertTrue(any(code in m.value and 'class="hero"' in m.value for m in app.markdown))
            self.assertEqual(len(app.get("plotly_chart")), 1)
            proto = app.get("plotly_chart")[0].proto
            self.assertTrue(json.loads(proto.config)["staticPlot"])
            self.assertFalse(json.loads(proto.config)["scrollZoom"])
            layout = json.loads(proto.spec)["layout"]
            self.assertFalse(layout["dragmode"])
            self.assertTrue(layout["xaxis"]["fixedrange"])
            self.assertTrue(layout["yaxis"]["fixedrange"])
        app.number_input[0].set_value(500).run()
        self.assertEqual(len(app.metric), 4)
        before = app.metric[-1].value
        app.slider[0].set_value(15).run()
        self.assertNotEqual(before, app.metric[-1].value)
        for slider in app.slider[1:]:
            slider.set_value(0)
        app.run()
        self.assertTrue(app.warning)
        next(b for b in app.button if b.label == "Đặt lại trọng số").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.slider[1].value, 25)


    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("accounts.provider_ready", return_value=False)
    @patch("refresh.job_status", return_value={"state":"pending"})
    @patch("markets.value_price_history", return_value=pd.Series(
        [80., 90., 100.], index=pd.DatetimeIndex([pd.Timestamp.today().normalize()-pd.DateOffset(years=10),
        pd.Timestamp.today().normalize()-pd.DateOffset(years=5),pd.Timestamp.today().normalize()-pd.Timedelta(days=1)])))
    @patch("markets.quote", return_value=(100, pd.Timestamp.now(tz="UTC").isoformat(), "Yahoo"))
    @patch("markets.enterprise", return_value=(5e12, "2026-12-22",
        {"ev":5e12,"cap":4e12,"price":100,"traded":pd.Timestamp.now(tz="UTC").isoformat()}))
    def test_auto_ev(self, *_):
        app = AppTest.from_file("app.py", default_timeout=30).run()
        app.selectbox(key="company").select("005930").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].label,"최근 주가")
        self.assertEqual(app.metric[1].label,"MyStockQuant Line")
        self.assertTrue(any(m.value=="5.00" and "조 원" in m.label for m in app.metric))
        self.assertEqual(len(app.get("plotly_chart")),2)
        first=app.get("plotly_chart")[0].proto
        spec=json.loads(first.spec)
        self.assertTrue(json.loads(first.config)["staticPlot"])
        self.assertEqual(spec["data"][1]["name"],"MyStockQuant Line")
        self.assertEqual(spec["layout"]["xaxis"]["dtick"],"M24")
        self.assertEqual((pd.Timestamp(spec["layout"]["xaxis"]["range"][1])-pd.Timestamp(spec["layout"]["xaxis"]["range"][0])).days//365,10)
        fair_before=app.metric[1].value
        app.slider[0].set_value(15).run()
        self.assertNotEqual(fair_before,app.metric[1].value)
        before = app.metric[-1].value
        app.number_input[0].set_value(200000).run()
        self.assertNotEqual(before, app.metric[-1].value)

