import unittest
import pandas as pd
from point_in_time import historical_gate,eligible_signals,dart_readiness,UNIVERSE_COLUMNS,FILING_COLUMNS
class PitTests(unittest.TestCase):
    def u(self,session="2024-04-01",code="005930",**kwargs):
        d=dict(market="KR",code=code,session=session,decision_at=session+"T15:30:00+09:00",known_at=session+"T15:30:00+09:00",
               market_cap_krw=500_000_000_000,listed=True,halted=False,managed=False,is_financial=False,instrument="COMMON",source="test")
        d.update(kwargs);return d
    def f(self,fiscal="2023-12-31",known="2024-03-28T13:00:00+09:00",code="005930",**kwargs):
        d=dict(market="KR",code=code,fiscal_end=fiscal,known_at=known,roe_pct=8.,debt_pct=100.,operating_profit=100.,filing_id="test-filing",source="test")
        d.update(kwargs);return d
    def test_future_filing_not_used(self):
        u=pd.DataFrame([self.u("2024-03-27"),self.u("2024-04-01")])
        r=historical_gate(u,pd.DataFrame([self.f()]))
        self.assertEqual(r.gate.tolist(),["missing","pass"])
        self.assertEqual(r.reason.iloc[0],"filing_not_available")
    def test_revision_older_period_does_not_displace_latest(self):
        fs=[self.f(fiscal="2022-12-31",known="2023-03-20T13:00:00+09:00",roe_pct=2),
            self.f(),self.f(fiscal="2022-12-31",known="2024-03-29T13:00:00+09:00",roe_pct=1)]
        r=historical_gate(pd.DataFrame([self.u()]),pd.DataFrame(fs))
        self.assertEqual(r.gate.iloc[0],"pass")
        self.assertEqual(r.fiscal_end.iloc[0],pd.Timestamp("2023-12-31"))
    def test_same_period_revision_only_after_known_time(self):
        fs=[self.f(),self.f(known="2024-04-02T10:00:00+09:00",roe_pct=2)]
        r=historical_gate(pd.DataFrame([self.u("2024-04-01"),self.u("2024-04-02")]),pd.DataFrame(fs))
        self.assertEqual(r.gate.tolist(),["pass","fail"])
    def test_late_snapshot_and_exact_session(self):
        r=historical_gate(pd.DataFrame([self.u(known_at="2024-04-01T16:00:00+09:00"),self.u("2024-04-02")]),pd.DataFrame([self.f()]))
        self.assertEqual(r.reason.tolist(),["snapshot_unavailable_at_decision","qualified"])
        sig=pd.Series(True,index=pd.to_datetime(["2024-04-01","2024-04-02","2024-04-03"]))
        self.assertEqual(eligible_signals(sig,r,"KR","005930").tolist(),[False,True,False])
    def test_missing_cap_halt_finance_and_preferences(self):
        codes=["005930","000001","000002","000003","000004"]
        u=pd.DataFrame([self.u(code=c,**x) for c,x in zip(codes,[{"market_cap_krw":None},{"halted":True},{"is_financial":True},{"instrument":"PREFERRED"},{"managed":True}])])
        f=pd.DataFrame([self.f(code=c) for c in codes])
        r=historical_gate(u,f).set_index("code")
        self.assertEqual(r.loc["005930","reason"],"historical_market_cap_missing")
        self.assertEqual(r.loc["000001","reason"],"halted")
        self.assertEqual(r.loc["000002","gate"],"finance")
        self.assertEqual(r.loc["000003","reason"],"non_common_instrument")
        self.assertEqual(r.loc["000004","reason"],"managed")
    def test_new_cap_boundary(self):
        u=pd.DataFrame([self.u(code="005930",market_cap_krw=50_000_000_000),
                        self.u(code="000001",market_cap_krw=49_999_999_999)])
        f=pd.DataFrame([self.f(code=c) for c in u.code])
        r=historical_gate(u,f).set_index("code")
        self.assertEqual(r.loc["005930","gate"],"pass")
        self.assertEqual(r.loc["000001","reason"],"market_cap_below_50bn")
    def test_zone_and_duplicate_validation(self):
        with self.assertRaises(ValueError):
            historical_gate(pd.DataFrame([self.u(known_at="2024-04-01 15:00")]),pd.DataFrame([self.f()]))
        with self.assertRaises(ValueError):
            historical_gate(pd.DataFrame([self.u(),self.u(market_cap_krw=1)]),pd.DataFrame([self.f()]))
    def test_empty_filing_history_is_missing(self):
        r=historical_gate(pd.DataFrame([self.u()]),pd.DataFrame(columns=FILING_COLUMNS))
        self.assertEqual(r.reason.iloc[0],"filing_not_available")
    def test_existing_receipts_do_not_claim_cap_or_provenance(self):
        r=dart_readiness()
        self.assertEqual(len(r),3)
        self.assertTrue(r.valid_receipts.gt(0).all())
        self.assertFalse(r.historical_cap.any())
        self.assertFalse(r.original_revision_verified.any())
