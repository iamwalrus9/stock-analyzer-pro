import unittest
import numpy as np
import pandas as pd
from us_pit import score_at, study_symbol, results_summary, SCORE_MIN
from us_pit_ui import load_results

class PointInTimeUS(unittest.TestCase):
    def setUp(self):
        self.days=pd.bdate_range("2017-01-02","2020-03-31")
        self.prices=pd.DataFrame({k:10.0 for k in ["Open","High","Low","Close","Adj Close"]},index=self.days)
        self.prices["Stock Splits"]=0.0
        self.f=pd.DataFrame([dict(filed="2017-01-10",fiscal_end="2016-12-31",accession="original",
            shares=100e6,share_date="2016-12-31",revenue=2e9,operating=500e6,profit=300e6,
            equity=1e9,liabilities=200e6,cash=100e6,debt=100e6,prior_rev=1.6e9,prior_net=250e6,
            minority=0,preferred=0)])
    def test_never_use_same_day_or_future_filing(self):
        for day in ("2017-01-09","2017-01-10"):
            self.assertEqual(score_at(self.f,self.prices,pd.Timestamp(day)),(None,"filing_missing"))
        day=pd.Timestamp("2017-01-11")
        s,reason=score_at(self.f,self.prices,day)
        self.assertEqual(reason,"ok")
        self.assertGreaterEqual(s["score"],SCORE_MIN)
        self.assertEqual(s["filing_date"],"2017-01-10")
        future=self.f.assign(filed="2017-02-01",profit=-1,accession="later")
        s2,reason=score_at(pd.concat([self.f,future]),self.prices,day)
        self.assertEqual(s,s2)
    def test_split_units_only(self):
        s,_=score_at(self.f,self.prices,pd.Timestamp("2017-01-11"))
        split=self.prices.copy()
        split["Close"]/=2
        split.loc["2018-01-02","Stock Splits"]=2
        s2,_=score_at(self.f,split,pd.Timestamp("2017-01-11"))
        self.assertEqual(s,s2)
    def test_trade_timing_and_cost(self):
        a,b=study_symbol("TEST",self.f,self.prices,self.days)
        self.assertEqual(set(a.days),{252,504})
        for r in a.itertuples():
            i=self.days.get_loc(pd.Timestamp(r.decision))
            self.assertEqual(pd.Timestamp(r.entry),self.days[i+1])
            self.assertEqual(pd.Timestamp(r.exit),self.days[i+1+r.days])
            self.assertAlmostEqual(r.return_pct,100*((1-.0015)**2-1))
            self.assertLess(r.filing_date,r.decision)
    def test_real_snapshot_reconciliation(self):
        s,c,a=load_results()
        self.assertEqual(len(c),100)
        self.assertEqual(s.processed.tolist(),[19,19])
        self.assertEqual(s.trades.tolist(),[0,0])
        self.assertTrue(s.avg.isna().all())
        self.assertTrue(s.winrate.isna().all())
        self.assertTrue(a.empty)

if __name__=="__main__": unittest.main()
