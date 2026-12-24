import copy
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from accounts import SyncError
from quality_engine import DEFAULT_WEIGHTS


class Sync(unittest.TestCase):
    @patch("refresh.market_frame",side_effect=ValueError)
    @patch("refresh.daily_frames",side_effect=ValueError)
    @patch("accounts.provider_ready", return_value=False)
    @patch("refresh.job_status", return_value={"state":"pending"})
    @patch("markets.quote",side_effect=ValueError)
    @patch("markets.enterprise",side_effect=ValueError)
    @patch("markets.supplement",side_effect=ValueError)
    def test_two_sessions(self,*_):
        state=dict(weights=DEFAULT_WEIGHTS.copy(),favorites=[],target=10)
        token = "x"*43
        def server(action,key="",**args):
            if action!="create" and key!=token:
                raise SyncError(401)
            if action=="weights":
                state.update(weights=args["weights"],target=args["target"])
            if action=="add":
                state["favorites"].append(args["code"])
            result={"state":copy.deepcopy(state),"etag":str(len(str(state)))}
            if action=="create":
                result["key"]=token
            return result

        def click(app,text):
            next(b for b in app.button if b.label==text).click().run()
            self.assertFalse(app.exception)

        with patch("accounts.call", side_effect=server):
            first=AppTest.from_file("app.py",default_timeout=25).run()
            click(first,"새 계정 만들기")
            click(first,"보관 완료 · 키 숨기기")
            first.slider(key="growth").set_value(67).run()
            first.slider(key="target_multiple").set_value(12).run()
            first.selectbox(key="company").select("005930").run()
            click(first,"☆ 관심종목 추가")
            second=AppTest.from_file("app.py",default_timeout=25).run()
            second.text_input[0].set_value(token)
            click(second,"로그인")
            self.assertEqual(second.slider(key="growth").value,67)
            self.assertEqual(second.slider(key="target_multiple").value,12)
            second.selectbox(key="company").select("005930").run()
            self.assertIn("★ 관심종목 삭제",[b.label for b in second.button])
            click(second,"로그아웃")
            self.assertEqual(second.slider(key="growth").value,20)
            self.assertNotIn("_token",second.session_state)

