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
        from accounts import SyncError
        # Test the actual login workflow, not a client-side toggle.
        token="x"*43
        def server(action,key="",**fields):
            if key!=token:raise SyncError(401)
            return {"state":{"weights":DEFAULT_WEIGHTS.copy(),"favorites":[],"target":10},"etag":"test"}
        with patch("accounts.call",side_effect=server):
            app=AppTest.from_file("app.py",default_timeout=30).run()
            app.slider(key="growth").set_value(45).run()
            app.segmented_control(key="view").set_value(1).run()
            self.assertFalse(app.exception)
            preview=app.dataframe[0].value
            self.assertEqual(len(preview),5)
            self.assertEqual(preview["순위"].tolist(),[1,2,3,4,5])
            self.assertEqual(list(preview.columns),["순위","기업","점수","저평가율 %","시총 (억 원)"])
            self.assertFalse(app.get("download_button"))
            self.assertFalse(any(w.key=="show_rank_factors" for w in app.checkbox))
            self.assertFalse(any(w.key=="growth" for w in app.slider))
            app.button(key="rank_login").click().run()
            self.assertTrue(app.session_state["_login_prompt"])
            self.assertFalse(any(w.key=="filter_quality" for w in app.slider))
            self.assertFalse(any("기술적 신호 검색" in x.label for x in app.expander))
            app.text_input[0].set_value("incorrect")
            next(b for b in app.button if b.label=="로그인").click().run()
            self.assertTrue(app.error)
            self.assertEqual(len(app.dataframe[0].value),5)
            app.text_input[0].set_value(token)
            next(b for b in app.button if b.label=="로그인").click().run()
            self.assertFalse(app.exception)
            self.assertGreater(len(app.dataframe[0].value),5)
            self.assertTrue(app.get("download_button"))
            app.checkbox(key="show_rank_factors").check().run()
            self.assertIn("수익성",app.dataframe[0].value.columns)
            self.assertIn("ROE %",app.dataframe[0].value.columns)
            for language in ["English","Tiếng Việt","한국어"]:
                app.selectbox(key="language").select(language).run()
                app.selectbox(key="rank_country").select("US").run()
                self.assertFalse(app.exception)
                self.assertGreater(len(app.dataframe[0].value),5)
            self.assertFalse(app.exception)
            self.assertTrue(any("기술적 신호 검색" in x.label for x in app.expander))
            self.assertTrue(any("상세 필터" in x.label for x in app.expander))
            app.slider(key="filter_quality").set_value(65).run()
            app.slider(key="rank_min_score").set_value(80).run()
            self.assertTrue(app.dataframe[0].value["점수"].ge(80).all())
            self.assertEqual(app.dataframe[0].value["순위"].tolist(),list(range(1,len(app.dataframe[0].value)+1)))
            app.selectbox(key="rank_country").select("ALL").run()
            self.assertFalse(app.exception)
            next(b for b in app.button if b.label=="로그아웃").click().run()
            app.segmented_control(key="view").set_value(1).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),5)
            self.assertFalse(app.get("download_button"))

    def test_small_cap_preview_no_hidden_rows(self):
        from screen_ui import render_ranking
        from unittest.mock import Mock
        data=pd.DataFrame([dict(code=f"T{i}",name=f"Company {i}",score=90-i,quality=80,discount=25,
                                cap_krw=5e10+i*1e9,roe_pct=10,debt_pct=50)
                           for i in range(8)],index=range(1,9))
        t=lambda ko,en,vi:ko
        with patch("screen_ui.st") as st,patch("screen_ui.login_prompt") as prompt:
            render_ranking(t,data,False,[])
            shown=st.dataframe.call_args.args[0]
            self.assertEqual(len(shown),5)
            self.assertTrue(shown["기업"].str.contains("소형주").all())
            self.assertFalse(shown["기업"].str.contains("Company 5").any())
            st.download_button.assert_not_called()
            prompt.assert_called_once()
