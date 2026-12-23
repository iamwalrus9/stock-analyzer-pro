import unittest
from unittest.mock import patch

from quality_engine import DEFAULT_WEIGHTS
from ranking import evaluate, rank
from screen_ui import open_ranked, snapshot
from refresh import current
from watchlist import selected


class State(dict):
    __setattr__ = dict.__setitem__


class UnifiedTests(unittest.TestCase):
    def test_same_score_and_discount(self):
        base = snapshot()
        for weights, target in [(DEFAULT_WEIGHTS,10), (dict(DEFAULT_WEIGHTS,growth=73),16)]:
            ranked = rank(base, weights, target, 40, 5)
            self.assertFalse(ranked.empty)
            for _, item in ranked.iloc[[0,-1]].iterrows():
                row = evaluate(base[base.code.eq(item.code)], weights, target).iloc[0]
                for key in [*weights, "quality", "score", "discount"]:
                    self.assertAlmostEqual(row[key], item[key])

    def test_click_and_saved_navigation(self):
        state = State(ranked={"selection":{"cells":[[1,"name"]]}},watchlist={"open":"AAPL"})
        with patch("streamlit.session_state", state):
            open_ranked(["AAPL","005930"])
            self.assertEqual((state["view"],state["company"]),(0,"005930"))
            selected()
            self.assertEqual(state["company"],"AAPL")
            state["watchlist"]["open"] = "invalid"
            selected()
            self.assertEqual(state["company"],"AAPL")

    @patch("refresh.daily_frames", side_effect=ValueError)
    def test_refresh_and_recovery(self, _):
        base = snapshot()
        def feed(market,region,window):
            if window==2 and market=="KR":
                raise ConnectionError()
            return base[base.market==market].drop(columns=["market","symbol","name"]).assign(asof=str(window))
        with patch("streamlit.session_state",State()), patch("refresh.market_frame",side_effect=feed):
            with patch("refresh.time.time",return_value=901):
                data, errors, window = current(base)
                self.assertEqual((len(data), errors, window),(9788,[],1))
            with patch("refresh.time.time",return_value=1801):
                data, errors, window = current(base)
                self.assertEqual(errors,["KR"])
                self.assertEqual(data.groupby("market")["asof"].first().to_dict(),{"KR":"1","US":"2"})
