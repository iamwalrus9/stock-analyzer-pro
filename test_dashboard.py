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
            app.selectbox[1].select(language).run()
            app.selectbox[0].select(code).run()
            self.assertFalse(app.exception)
            self.assertIn(code, app.markdown[1].value)
            self.assertEqual(len(app.get("plotly_chart")), 1)
            proto = app.get("plotly_chart")[0].proto
            self.assertTrue(json.loads(proto.config)["staticPlot"])
            self.assertFalse(json.loads(proto.config)["scrollZoom"])
            layout = json.loads(proto.spec)["layout"]
            self.assertFalse(layout["dragmode"])
            self.assertTrue(layout["xaxis"]["fixedrange"])
            self.assertTrue(layout["yaxis"]["fixedrange"])
        app.number_input[0].set_value(500).run()
        self.assertEqual(len(app.metric), 1)
        before = app.metric[0].value
        app.slider[0].set_value(15).run()
        self.assertNotEqual(before, app.metric[0].value)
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
    @patch("markets.quote", return_value=(100, "2026-12-22", "Yahoo"))
    @patch("markets.enterprise", return_value=(5e12, "2026-12-22"))
    def test_auto_ev(self, *_):
        app = AppTest.from_file("app.py", default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[1].value, "5.00")
        self.assertIn("조 원", app.metric[1].label)
        before = app.metric[-1].value
        app.number_input[0].set_value(200000).run()
        self.assertNotEqual(before, app.metric[-1].value)

