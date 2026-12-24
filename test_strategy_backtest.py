import unittest
import numpy as np
import pandas as pd
from strategy_backtest import signals, backtest, summarize, completed_history, short_signals, track_summary, rank_performance, TRACKS

class Backtests(unittest.TestCase):
    def prices(self):
        idx=pd.bdate_range("2011-01-01",periods=3800)
        x=np.arange(len(idx))
        close=100+0.02*x+20*np.sin(x/35)+8*np.sin(x/5)
        return pd.DataFrame({"Open":close,"High":close+2,"Low":close-2,"Close":close},index=idx)
    def test_no_future_bars(self):
        d=self.prices()
        cut=2500
        pd.testing.assert_frame_equal(signals(d).iloc[:cut],signals(d.iloc[:cut]))
    def test_strict_counts(self):
        f=signals(self.prices())
        for mode in "ABC":
            selected=f[f[mode]]
            self.assertTrue((selected["count"]>=6).all())
            self.assertTrue((selected["week_count"]>=2).all())
            self.assertTrue((selected["month_count"]>=2).all())
    def test_exclude_intraday_bar_by_market(self):
        d=pd.DataFrame({"Close":[100,101,102]},index=pd.to_datetime(["2026-12-22","2026-12-23","2026-12-24"]))
        timestamp=pd.Timestamp("2026-12-24 02:00",tz="UTC")
        self.assertEqual(completed_history(d,"005930.KS",timestamp).index[-1],pd.Timestamp("2026-12-23"))
        self.assertEqual(completed_history(d,"AAPL",timestamp).index[-1],pd.Timestamp("2026-12-22"))
    def test_next_open_and_cost(self):
        d=pd.DataFrame({"Open":[100,110,130,150,160],"Close":[100,115,135,150,160]},index=pd.bdate_range("2020-01-01",periods=5))
        s=pd.Series([True,False,False,False,False],index=d.index)
        trades,curve,opened=backtest(d,s,2,10)
        self.assertEqual(trades.iloc[0]["entry"],d.index[1])
        self.assertEqual(trades.iloc[0]["exit"],d.index[3])
        self.assertAlmostEqual(curve.iloc[-1],150/110*.999**2)
        self.assertFalse(opened)
    def test_open_trade_not_win(self):
        d=self.prices().iloc[:5]
        s=pd.Series([True,False,False,False,False],index=d.index)
        trades,curve,opened=backtest(d,s,21,10)
        self.assertTrue(trades.empty)
        self.assertTrue(opened)
        self.assertNotEqual(curve.iloc[-1],1.0)
    def test_extended_results(self):
        d=self.prices()
        table,curves,benchmark=summarize(d,signals(d),15,d.index[1000])
        self.assertEqual(len(table),18)
        self.assertEqual(len(curves),18)
        self.assertIn(756,table.days.values)
        self.assertEqual(benchmark.iloc[0],1)

    def test_short_no_future_and_tracks(self):
        d=self.prices(); cut=2500
        pd.testing.assert_frame_equal(short_signals(d).iloc[:cut],short_signals(d.iloc[:cut]))
        for track,horizons in TRACKS.items():
            table,_,_=track_summary(d,track,15,d.index[900])
            self.assertEqual(set(table.days),set(horizons))
            self.assertTrue((table.wins<=table.trades).all())
            self.assertTrue((table.mdd<=0).all())
        table,_,_=track_summary(d,"short",15,d.index[900],"recent")
        self.assertEqual(len(table),30)

    def test_rank_sample_gate(self):
        d=pd.DataFrame({"strategy":["tiny","enough","other"],"trades":[1,25,20],"daily":[99.,1.,.5]})
        r=rank_performance(d)
        self.assertEqual(r.strategy.tolist(),["enough","other","tiny"])
        self.assertTrue(pd.isna(r.iloc[-1]["rank"]))

    def test_page_run_on_click(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        with patch("refresh.market_frame",side_effect=ValueError),patch("refresh.daily_frames",side_effect=ValueError),patch("accounts.provider_ready",return_value=False),patch("refresh.job_status",return_value={}),patch("markets.quote",side_effect=ValueError),patch("markets.enterprise",side_effect=ValueError),patch("markets.supplement",side_effect=ValueError),patch("strategy_backtest.price_history",return_value=self.prices().set_axis(pd.bdate_range(end=pd.Timestamp.today().normalize(),periods=3800))) as load:
            app=AppTest.from_file("app.py",default_timeout=30).run()
            app.segmented_control(key="view").set_value(2).run()
            app.selectbox(key="company").select("005930").run()
            load.assert_not_called()
            self.assertFalse(app.exception)
            app.checkbox(key="bt_experiments").uncheck().run()
            app.button(key="run_bt").click().run()
            load.assert_called_once()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),3)
            self.assertEqual(len(app.dataframe[1].value),9)
            app.button(key="stock_risk_run").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[2].value),5)
            app.radio(key="bt_track").set_value("short").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),6)
            load.assert_called_once()
