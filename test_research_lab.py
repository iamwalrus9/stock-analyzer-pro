import unittest
import numpy as np
import pandas as pd
from research_lab import lab_signals,market_regime
from strategy_backtest import summarize,rank_performance
from technical_scan import batch_research,aggregate_research
from unittest.mock import Mock

class ResearchLab(unittest.TestCase):
    def data(self):
        idx=pd.bdate_range("2012-01-02","2025-12-19"); x=np.arange(len(idx))
        close=100+.02*x+10*np.sin(x/11)
        return pd.DataFrame({"Open":close,"High":close+1,"Low":close-1,"Close":close,"Volume":1000+400*np.sin(x/4)},index=idx)

    def test_no_lookahead(self):
        d=self.data(); cut=2500
        for tr in ("short","long"):
            whole,methods=lab_signals(d,tr,d)
            part,_=lab_signals(d.iloc[:cut],tr,d.iloc[:cut])
            pd.testing.assert_frame_equal(whole.iloc[:cut],part)
        self.assertIn("A_CONFIRM",methods)
        s,_=lab_signals(d,"short",d)
        self.assertTrue((~s.RSI_MKT|s.RSI30).all())
        self.assertTrue((~s.RSI_MV|s.RSI_MKT).all())

    def test_missing_inputs_are_not_false_zero_trade_strategies(self):
        d=self.data().drop(columns="Volume")
        _,methods=lab_signals(d,"short",None)
        self.assertNotIn("RSI_MKT",methods)
        _,methods=lab_signals(d,"short",d)
        self.assertIn("RSI_MKT",methods);self.assertNotIn("RSI_MV",methods)

    def test_matched_market_excess_and_split(self):
        d=self.data().iloc[:10]
        sig=pd.DataFrame({"X":[True]+[False]*9},index=d.index)
        out,_,_=summarize(d,sig,15,d.index[0],(2,),("X",),market_prices=d)
        self.assertEqual(out.market_count.iloc[0],1)
        self.assertAlmostEqual(out.market_excess.iloc[0],0.)
        early,_,_=summarize(d,sig,15,d.index[0],(2,),("X",),end=d.index[3],market_prices=d)
        self.assertEqual(early.trades.iloc[0],0)

    def test_all_tracks_experiments_and_market_benchmark(self):
        d=self.data(); c=pd.DataFrame([("A","A","US","Alpha")],columns=["code","symbol","market","name"])
        fetch=Mock(side_effect=[pd.concat({"SPY":d},axis=1),pd.concat({"A":d},axis=1)])
        data,errors,_=batch_research(c,"all",15,fetch=fetch,now=pd.Timestamp("2025-12-20"),experiments=True)
        self.assertEqual(fetch.call_count,2)
        self.assertTrue(errors.empty)
        self.assertEqual(set(data.period),{"full","recent","early"})
        self.assertTrue({"A_CONFIRM","RSI_MKT","RSI_MV"}.issubset(set(data.strategy)))
        agg=aggregate_research(data.loc[(data.track=="short")&(data.period=="full")])
        self.assertTrue(agg.market_count.gt(0).any())
        self.assertTrue(rank_performance(agg,"market_excess")["rank"].isna().all())

    def test_experimental_ui_rank_and_period_switch(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        d=self.data().set_axis(pd.bdate_range(end=pd.Timestamp.today().normalize()-pd.Timedelta(days=1),periods=len(self.data())))
        app=AppTest.from_string("""
import pandas as pd
from technical_scan import render_track_research
d=pd.DataFrame([("A","A","US","Alpha")],columns=["code","symbol","market","name"])
render_track_research(lambda k,e,v:k,d,(("US","now"),))
""",default_timeout=30)
        def run(c,track,fee,progress=None,experiments=False):
            fetch=Mock(side_effect=[pd.concat({"SPY":d},axis=1),pd.concat({"A":d},axis=1)])
            return batch_research(c,track,fee,fetch=fetch,experiments=experiments)
        with patch("technical_scan.batch_research",side_effect=run) as run_mock:
            app.run(); app.button(key="run_batch_research").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),10)
            app.radio(key="research_sort_short").set_value("market_excess").run()
            app.radio(key="research_period_short").set_value("early").run()
            app.radio(key="research_track").set_value("long").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),21)
            run_mock.assert_called_once()
