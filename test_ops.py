import unittest
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from ops_ui import fingerprint,is_authorized
from refresh import public_refresh_notice

T=lambda a,b,c:a

class OperatorUI(unittest.TestCase):
    def test_auth_requires_config_and_expiration(self):
        secret="test-only-not-production-password"
        auth={"_ops_auth":(fingerprint(secret),100)}
        self.assertTrue(is_authorized(secret,auth,now=99))
        self.assertFalse(is_authorized(secret,auth,now=100))
        self.assertFalse(is_authorized("different-secret",auth,now=99))
        self.assertFalse(is_authorized(None,auth,now=99))

    def test_stale_warning_only_when_needed(self):
        now=pd.Timestamp("2026-12-24T10:00:00Z")
        data=pd.DataFrame({"market":["KR","US"],"asof":["2026-12-24 09:45","2026-12-23 10:00"]})
        with patch("streamlit.warning") as warn:
            public_refresh_notice(data,[],T,now)
            public_refresh_notice(data,["KR"],T,now)
            warn.assert_not_called()
            public_refresh_notice(data,["US"],T,now)
            warn.assert_called_once()

    @patch("accounts.provider_ready",return_value=False)
    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("refresh.job_status",return_value={})
    def test_public_ranking_never_fetches_status(self,status,*_):
        app=AppTest.from_file("app.py",default_timeout=30).run()
        for mode in (1,3):
            app.segmented_control(key="view").set_value(mode).run()
            self.assertFalse(app.exception)
            captions=" ".join(x.value for x in app.caption)
            for label in ("화면 데이터 · 15분 갱신","마지막 예약 성공","무접속 데이터 최종 저장"):
                self.assertNotIn(label,captions)
        status.assert_not_called()

    def test_private_view_requires_login_and_explicit_fetch(self):
        secret="test-only-not-production-password"
        frame=pd.DataFrame({"market":["KR","US"],"asof":["2026-12-24 09:45","2026-12-24 10:00"]})
        status={"state":"success","lastScheduledSuccess":"2026-12-23T22:26:00Z","lastSuccess":"2026-12-23T22:26:00Z","attempts":1}
        app=AppTest.from_file("app.py",default_timeout=30)
        app.query_params["ops"]="1"
        with patch("ops_ui.get_ops_secret",return_value=None),patch("ops_ui.current") as current:
            app.run()
            self.assertFalse(app.exception)
            self.assertTrue(any("운영자 접근 설정" in x.value for x in app.info))
            current.assert_not_called()
        with patch("ops_ui.get_ops_secret",return_value=secret),patch("ops_ui.current",return_value=(frame,[],1)) as current,patch("refresh.job_status",return_value=status) as job:
            app.run()
            current.assert_not_called()
            app.text_input(key="ops_password").set_value("wrong")
            next(b for b in app.button if b.label=="확인").click().run()
            self.assertTrue(app.error)
            job.assert_not_called()
            app.text_input(key="ops_password").set_value(secret)
            next(b for b in app.button if b.label=="확인").click().run()
            self.assertFalse(app.exception)
            current.assert_not_called()
            job.assert_not_called()
            self.assertTrue(any("저장 및 동기화" in x.value for x in app.subheader))
            self.assertTrue(any("v17.7" in x.value for x in app.caption))
            app.button(key="ops_check").click().run()
            current.assert_called_once()
            job.assert_called_once()
            self.assertTrue(any("마지막 예약 성공" in x.value for x in app.caption))
