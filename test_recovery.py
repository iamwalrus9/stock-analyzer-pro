import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest

import refresh
from accounts import call,SyncError
from quality_engine import DEFAULT_WEIGHTS


class Recovery(unittest.TestCase):
    def test_market_retries(self):
        with patch("refresh.fetch_market",side_effect=[OSError(),ValueError(),42]), patch("refresh.time.sleep") as delay:
            self.assertEqual(refresh.market_frame.__wrapped__("KR","korea",1),42)
            self.assertEqual([args.args[0] for args in delay.call_args_list],[1,3])
        with patch("refresh.fetch_market",side_effect=OSError()) as fail, patch("refresh.time.sleep"):
            with self.assertRaises(OSError):
                refresh.market_frame.__wrapped__("US","america",1)
            self.assertEqual(fail.call_count,3)

    def test_clock(self):
        self.assertEqual(refresh.kst("2026-12-23T22:10:00Z"),"2026-12-24 07:10")
        self.assertEqual(refresh.kst(None),"—")

    @patch("accounts.provider_ready",return_value=True)
    @patch("refresh.job_status",return_value={"state":"pending"})
    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("markets.quote",side_effect=ValueError)
    @patch("markets.enterprise",side_effect=ValueError)
    @patch("markets.supplement",side_effect=ValueError)
    def test_exchange(self,*_):
        profile=dict(key="v1."+"a"*80,etag="a",state=dict(favorites=["005930"],
                     weights=dict(DEFAULT_WEIGHTS,growth=53),target=14))
        app=AppTest.from_file("app.py",default_timeout=30).run()
        app.text_input[0].set_value("user@example.com")
        app.text_input[1].set_value("short-lived-test-code")
        with patch("accounts.call",return_value=profile) as request:
            next(b for b in app.button if b.label=="인증 완료").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(request.call_args.args[0],"exchange")
            self.assertEqual(app.slider(key="growth").value,53)

    def test_rejected_token(self):
        with self.assertRaises(SyncError):
            call("get", "incorrect")
