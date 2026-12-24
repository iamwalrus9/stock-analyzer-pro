import unittest
import numpy as np
import pandas as pd
from risk_lab import risk_backtest,metrics,portfolio_research,collect_prices
from strategy_backtest import backtest
from unittest.mock import Mock

class RiskLab(unittest.TestCase):
    def frame(self):
        idx=pd.bdate_range("2012-01-02","2025-12-19"); x=np.arange(len(idx))
        c=100+.02*x+10*np.sin(x/11)
        return pd.DataFrame({"Open":c,"High":c+1,"Low":c-1,"Close":c,"Volume":1000+400*np.sin(x/4)},index=idx)

    def test_baseline_matches_previous_engine(self):
        f=self.frame().iloc[:100];sig=pd.Series(np.arange(len(f))%12==0,index=f.index)
        trades,curve,opened=backtest(f,sig,5,15)
        got,eq,exposure,op=risk_backtest(f,sig,5,15)
        np.testing.assert_allclose(got["return"],trades["return"])
        pd.testing.assert_series_equal(eq,curve)
        self.assertEqual(op,opened)

    def test_stop_uses_following_open_not_stop_price(self):
        idx=pd.bdate_range("2025-01-01",periods=5)
        f=pd.DataFrame({"Open":[100,100,100,70,72],"Close":[100,100,80,71,72]},index=idx)
        s=pd.Series([True,False,False,False,False],index=idx)
        t,c,e,op=risk_backtest(f,s,20,0,"STOP15")
        self.assertEqual(len(t),1)
        self.assertAlmostEqual(t["return"].iloc[0],-.30)
        self.assertEqual(t.days.iloc[0],2)
        self.assertTrue(t.risk_exit.iloc[0])
        self.assertFalse(op)

    def test_trailing_uses_close_and_no_lookahead(self):
        idx=pd.bdate_range("2025-01-01",periods=6)
        f=pd.DataFrame({"Open":[100,100,100,120,88,85],"Close":[100,100,120,90,88,85]},index=idx)
        s=pd.Series([True,False,False,False,False,False],index=idx)
        t,c,e,_=risk_backtest(f,s,20,0,"TRAIL20")
        self.assertAlmostEqual(t["return"].iloc[0],-.12)
        _,prefix,_,_=risk_backtest(f.iloc[:4],s,20,0,"TRAIL20")
        pd.testing.assert_series_equal(prefix,c.iloc[:4])

    def test_drawdown_includes_initial_capital(self):
        c=pd.Series([.8,.9,.7],index=pd.bdate_range("2025-01-01",periods=3))
        self.assertAlmostEqual(metrics(c)["mdd"],-30.)

    def test_portfolio_same_sleeves_baseline_and_market_separation(self):
        d=self.frame()
        c=pd.DataFrame([("X","X","US","Alpha"),("Y","Y","KR","Beta")],columns=["code","symbol","market","name"])
        r=portfolio_research(c,{"X":d,"Y":d},{"US":d,"KR":d},0,now="2025-12-20",designs={"short":(("RSI30",),(5,),("HOLD","STOP5"))})
        self.assertEqual(set(r.market),{"KR","US"})
        self.assertEqual(set(r.period),{"full","early","recent"})
        self.assertTrue(r.sleeves.eq(1).all())
        self.assertTrue(r.requested.eq(1).all())
        self.assertTrue(r[r.rule.eq("HOLD")].mdd_improvement.eq(0).all())
        self.assertTrue(r[r.rule.eq("HOLD")].cagr_change.eq(0).all())
        self.assertTrue(r.mdd.le(0).all())
        self.assertTrue(r.exposure_pct.between(0,100).all())
        self.assertEqual(set(r.allocation_pct),{100,70,50})
        full=r[(r.market=="US")&(r.period=="full")&(r.rule=="HOLD")].set_index("allocation_pct")
        self.assertGreaterEqual(full.loc[50,"mdd"],full.loc[100,"mdd"])
        self.assertAlmostEqual(full.loc[50,"total"],full.loc[100,"total"]*.5)
        self.assertAlmostEqual(full.loc[50,"benchmark_total"],full.loc[100,"benchmark_total"]*.5)
        self.assertAlmostEqual(full.loc[100,"same_stock_cagr"],full.loc[100,"benchmark_cagr"])

    def test_collect_prices_uses_proxies_once_and_stock_once(self):
        f=self.frame()
        c=pd.DataFrame([("X","X","US","Alpha")],columns=["code","symbol","market","name"])
        fetch=Mock(side_effect=[pd.concat({"SPY":f},axis=1),pd.concat({"X":f},axis=1)])
        frames,proxies,errors=collect_prices(c,fetch,now=pd.Timestamp("2025-12-20"))
        self.assertEqual(fetch.call_count,2); self.assertFalse(errors)
        self.assertIn("X",frames);self.assertIn("US",proxies)

    def test_risk_ui_with_saved_snapshot(self):
        from streamlit.testing.v1 import AppTest
        d=self.frame()
        app=AppTest.from_string("""
import pandas as pd
from risk_lab import render_risk_lab
d=pd.DataFrame([("X","X","US","Alpha")],columns=["code","symbol","market","name"])
render_risk_lab(lambda k,e,v:k,d,(("US","now"),))
""")
        from unittest.mock import patch
        from risk_lab import portfolio_research
        def run(*args,**kwargs):
            c=args[0]
            result=portfolio_research(c,{"X":d},{"US":d},0,now="2025-12-20")
            return result,{}
        with patch("risk_lab.run_portfolio_lab",side_effect=run) as call:
            app.run();app.button(key="risk_run").click().run()
            self.assertFalse(app.exception);self.assertEqual(len(app.dataframe[0].value),5)
            app.radio(key="risk_track").set_value("short").run()
            self.assertFalse(app.exception);self.assertEqual(len(app.dataframe[0].value),4)
            call.assert_called_once()
