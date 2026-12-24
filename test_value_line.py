import unittest
import pandas as pd
import numpy as np
from unittest.mock import patch
from value_line import fair_series, recent_quote, scenario_chart
from markets import value_price_history


class ValueLine(unittest.TestCase):
    def test_equity_bridge_and_missing_years(self):
        data=pd.DataFrame({"year":[2016,2018,2024,2025],"operating":[30,0,50,70]})
        anchor=dict(ev=600,cap=500,price=50)
        fair,estimate=fair_series(data,10,anchor,"2026-12-24")
        self.assertEqual(estimate,60)
        self.assertEqual(fair.loc["2016-12-31"],20)
        self.assertTrue(np.isnan(fair.loc["2017-12-31"]))
        self.assertTrue(np.isnan(fair.loc["2018-12-31"]))
        self.assertEqual(fair.loc["2026-12-24"],60)
        # The exact same enterprise value as the current market gives its current stock price.
        self.assertEqual(fair_series(data,600/70,anchor,"2026-12-24")[1],50)
        self.assertIsNone(fair_series(data,10,{"ev":600,"price":50},"2026-12-24")[1])
        self.assertIsNone(fair_series(data,10,anchor,"2028-01-01")[1])
        data.loc[3,"operating"]=-10
        self.assertIsNone(fair_series(data,10,anchor,"2026-12-24")[1])

    def test_fiscal_end(self):
        d=pd.DataFrame({"year":[2024,2025],"operating":[50,70],
                        "fiscal_end":["2024-06-30","2025-06-30"]})
        f,v=fair_series(d,10,dict(ev=600,cap=500,price=50),"2026-06-15")
        self.assertIn(pd.Timestamp("2024-06-30"),f.index)
        self.assertEqual(v,60)

    def test_quote_freshness_and_chart(self):
        now=pd.Timestamp("2026-12-24",tz="UTC")
        self.assertIsNone(recent_quote(100,None,now))
        self.assertIsNone(recent_quote(100,"2026-11-01",now))
        self.assertEqual(recent_quote(100,"2026-12-23",now),100)
        prices=pd.Series([1,2],index=pd.to_datetime(["2015-01-01","2026-12-23"]))
        fair=pd.Series([3],index=pd.to_datetime(["2026-12-24"]))
        chart=scenario_chart(prices,fair,2,3,lambda a,b,c:a,"KRW","2026-12-24")
        self.assertEqual(len(chart.data[0].x),1)
        self.assertEqual(pd.Timestamp(chart.layout.xaxis.range[0]),pd.Timestamp("2016-12-24"))
        self.assertTrue(chart.layout.xaxis.fixedrange)
        self.assertFalse(chart.layout.dragmode)

    def test_currency_and_history(self):
        response={"chart":{"result":[{"meta":{"currency":"KRW","exchangeTimezoneName":"Asia/Seoul"},
                  "timestamp":[1766361600,1766966400],"indicators":{"quote":[{"close":[100,None]}]}}]}}
        with patch("markets.fetch",return_value=response) as fetch:
            result=value_price_history.__wrapped__("005930.KS","KRW")
            self.assertEqual(result.iloc[0],100)
            self.assertEqual(len(result),1)
            self.assertEqual(fetch.call_args.kwargs["range"],"10y")
            with self.assertRaises(ValueError):
                value_price_history.__wrapped__("005930.KS","USD")
