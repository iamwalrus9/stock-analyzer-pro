import unittest
import numpy as np
import pandas as pd
from eligibility import assess_quality,gate_frame
from ranking import features

class Gates(unittest.TestCase):
    def data(self):
        return pd.DataFrame([dict(code="005930",name="삼성전자",market="KR",currency="KRW",kind="stock",
             sector="Technology",cap=5e10,roe=5,operating=100,equity=100,liabilities=200,halted=False,
             price=100,ev=100,revenue=400,profit=10,sales_growth=5,profit_growth=5,fy=2025,
             bar=pd.Timestamp("2026-12-23",tz="UTC").timestamp())])
    def test_boundaries(self):
        d=self.data()
        self.assertEqual(assess_quality(d).gate.iloc[0],"pass")
        for col,value,expected in [("cap",5e10-1,"market_cap"),("roe",4.99,"roe"),("operating",0,"operating_loss"),
                                   ("liabilities",201,"debt"),("roe",np.nan,"missing"),("sector","","missing"),
                                   ("cap",np.nan,"missing"),("name","삼성전자우","instrument"),("name","기업인수목적","instrument"),
                                   ("halted",True,"halted")]:
            self.assertEqual(assess_quality(d.assign(**{col:value})).gate.iloc[0],expected)
    def test_finance_separate(self):
        d=self.data().assign(sector="Finance",liabilities=1000)
        self.assertEqual(assess_quality(d).gate.iloc[0],"finance")
    def test_us_fx(self):
        d=self.data().assign(market="US",currency="USD",cap=3.5e7,name="Example")
        self.assertEqual(assess_quality(d,None).gate.iloc[0],"missing")
        self.assertEqual(assess_quality(d,1500).gate.iloc[0],"pass")
        self.assertEqual(assess_quality(d,1400).gate.iloc[0],"market_cap")
    def test_legacy_missing(self):
        d=self.data().assign(reason="ok").drop(columns=["cap","roe","sector"])
        self.assertEqual(gate_frame(d).gate.iloc[0],"missing")
    def test_feature_output(self):
        d=features(self.data(),pd.Timestamp("2026-12-24",tz="UTC"))
        self.assertEqual(d.gate.iloc[0],"pass")
        self.assertEqual(d.debt_pct.iloc[0],200)

    def test_daily_schema_backward_compatible(self):
        import gzip,json
        from unittest.mock import patch,Mock
        from daily import daily_frames
        stamp=pd.Timestamp.now(tz="UTC")
        base=pd.DataFrame([{"code":"005930","name":"삼성전자","symbol":"005930.KS","market":"KR"},
                           {"code":"AAPL","name":"Apple","symbol":"AAPL","market":"US"}])
        def row(code):
            return [code,1,4,1,2,1,1,2,5,5,5,"stock",stamp.timestamp(),stamp.year]
        payload={"stamp":stamp.isoformat(),"KR":[row("005930")],"US":[row("AAPL")]}
        for version in (2,3):
            if version==3:
                payload.update(KRv3=[row("005930")+[3e11,"Technology"]],USv3=[row("AAPL")+[3e8,"Technology"]])
            response=Mock(content=gzip.compress(json.dumps(payload).encode()))
            with patch("daily.directory",return_value=base),patch("daily.requests.get",return_value=response),patch("markets.usdkrw",return_value=1500):
                got=daily_frames.__wrapped__()
            for market in ("KR","US"):
                self.assertEqual(got[market].gate.iloc[0],"pass" if version==3 else "missing")
