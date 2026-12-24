import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from quality_engine import DEFAULT_WEIGHTS
from ranking import rank
from screen_ui import snapshot


class Screening(unittest.TestCase):
    def test_ranking(self):
        frame = pd.DataFrame([
            dict(code=code, multiple=multiple, profitability=p, growth=g, stability=70,
                 strength=60, reason=reason)
            for code,multiple,p,g,reason in [
                ("A",7,70,80,"ok"), ("B",7,80,70,"ok"), ("C",10,99,99,"ok"),
                ("D",5,99,99,"halted"), ("E",6,None,99,"ok")]])
        for key, first in [("profitability","B"), ("growth","E")]:
            w = dict.fromkeys(DEFAULT_WEIGHTS,0)
            w[key] = 100
            self.assertEqual(rank(frame,w,10,60,10).code.iloc[0],first)
        self.assertEqual(rank(frame,DEFAULT_WEIGHTS,10,60,0).code.tolist(),["B","A"])
        with self.assertRaises(ValueError):
            rank(frame,dict.fromkeys(DEFAULT_WEIGHTS,0),10,60,10)

    def test_audit(self):
        data = snapshot()
        self.assertTrue(data.code.is_unique)
        self.assertEqual(len(data),9788)
        result = rank(data,DEFAULT_WEIGHTS,10,60,10)
        self.assertGreater(len(result),0)
        self.assertTrue(result[["quote_ok","fy_ok","ev_ok"]].all().all())
        self.assertTrue(result.score.is_monotonic_decreasing)
        self.assertTrue(result.discount.ge(10).all())

    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("accounts.provider_ready", return_value=False)
    @patch("refresh.job_status", return_value={"state":"pending"})
    @patch("markets.quote", side_effect=ValueError)
    @patch("markets.enterprise", side_effect=ValueError)
    @patch("markets.supplement", side_effect=ValueError)
    def test_screen(self, *_):
        app = AppTest.from_file("app.py", default_timeout=30).run()
        app.slider(key="growth").set_value(45).run()
        app.segmented_control(key="view").set_value(1).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.slider(key="growth").value,45)
        self.assertIn("시총 (조 원)", app.dataframe[0].value.columns)
        self.assertIn("ROE %", app.dataframe[0].value.columns)
        self.assertIn("부채비율 %", app.dataframe[0].value.columns)
        self.assertNotIn("수익성", app.dataframe[0].value.columns)
        app.checkbox(key="show_rank_factors").check().run()
        self.assertIn("수익성", app.dataframe[0].value.columns)
        for language in ["English","Tiếng Việt","한국어"]:
            app.selectbox(key="language").select(language).run()
            self.assertFalse(app.exception)
            app.selectbox(key="rank_country").select("US").run()
            self.assertTrue((app.dataframe[0].value.iloc[:,2] == "US").all())
        self.assertFalse(any("기술적 신호 검색" in x.label for x in app.expander))
        app.segmented_control(key="view").set_value(3).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("기술적 신호 검색" in x.label for x in app.expander))
        app.slider(key="filter_quality").set_value(65).run()
        app.segmented_control(key="view").set_value(0).run()
        self.assertFalse(app.exception)

