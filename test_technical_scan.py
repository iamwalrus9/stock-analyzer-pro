import unittest
from unittest.mock import Mock
import pandas as pd
import numpy as np
from technical_scan import scan,batch_research,aggregate_research
class TechScan(unittest.TestCase):
    def test_retry_and_failure(self):
        idx=pd.bdate_range("2021-01-01","2025-12-19")
        x=np.arange(len(idx))
        price=100+np.sin(x/22)*10
        d=pd.DataFrame({"Open":price,"High":price+1,"Low":price-1,"Close":price},index=idx)
        candidates=pd.DataFrame([("A","A","US","Alpha"),("B","B","US","Beta")],columns=["code","symbol","market","name"])
        source=Mock(side_effect=[pd.concat({"A":d},axis=1),pd.DataFrame()])
        ok,failed,retry=scan(candidates,fetch=source,now=pd.Timestamp("2025-12-20"))
        self.assertEqual(ok.code.tolist(),["A"])
        self.assertEqual(failed.code.tolist(),["B"])
        self.assertEqual(failed.reason.iloc[0],"no_price")
        self.assertEqual(retry,1)
        self.assertEqual(source.call_count,2)
    def test_missing_recovered(self):
        idx=pd.bdate_range("2021-01-01","2025-12-19")
        d=pd.DataFrame({"Open":100,"High":101,"Low":99,"Close":100},index=idx)
        candidates=pd.DataFrame([("A","A","US","Alpha")],columns=["code","symbol","market","name"])
        source=Mock(side_effect=[pd.DataFrame(),d])
        ok,failed,retry=scan(candidates,fetch=source,now=pd.Timestamp("2025-12-20"))
        self.assertEqual(ok.code.tolist(),["A"])
        self.assertTrue(failed.empty)
        self.assertEqual(retry,1)

    def test_research_pool_and_short_history(self):
        idx=pd.bdate_range("2012-01-01","2025-12-19")
        x=np.arange(len(idx)); price=100+.02*x+10*np.sin(x/11)
        d=pd.DataFrame({"Open":price,"High":price+1,"Low":price-1,"Close":price},index=idx)
        candidates=pd.DataFrame([("A","A","US","Alpha"),("B","B","US","Beta")],columns=["code","symbol","market","name"])
        raw=pd.concat({"A":d,"B":d.iloc[-500:]},axis=1)
        data,failed,retries=batch_research(candidates,"short",15,fetch=Mock(return_value=raw),now=pd.Timestamp("2025-12-20"))
        self.assertEqual(set(data.code),{"A"}); self.assertEqual(failed.reason.tolist(),["history"])
        self.assertEqual(len(data),60); self.assertEqual(retries,0)
        agg=aggregate_research(data[data.period.eq("full")])
        self.assertEqual(len(agg),30)
        positive=agg[agg.trades.gt(0)]
        np.testing.assert_allclose(positive.winrate,100*positive.wins/positive.trades)

    def test_all_tracks_single_download(self):
        idx=pd.bdate_range("2012-01-01","2025-12-19")
        x=np.arange(len(idx)); price=100+.02*x+10*np.sin(x/11)
        frame=pd.DataFrame({"Open":price,"High":price+1,"Low":price-1,"Close":price},index=idx)
        candidates=pd.DataFrame([("A","A","US","Alpha"),("B","B","US","Beta")],columns=["code","symbol","market","name"])
        raw=pd.concat({"A":frame,"B":frame.loc["2015-01-01":]},axis=1)
        fetch=Mock(return_value=raw)
        data,errors,retries=batch_research(candidates,"all",15,fetch=fetch,now=pd.Timestamp("2025-12-20"))
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(set(data.track),{"short","mid","long"})
        self.assertEqual(set(data[data.code.eq("B")].track),{"short"})
        self.assertEqual(set(errors.track),{"mid","long"})
        self.assertEqual(retries,0)

    def test_research_ui_three_tracks(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        idx=pd.bdate_range("2012-01-01",pd.Timestamp.today().normalize()-pd.Timedelta(days=1))
        x=np.arange(len(idx)); price=100+.02*x+10*np.sin(x/11)
        frame=pd.DataFrame({"Open":price,"High":price+1,"Low":price-1,"Close":price},index=idx)
        app=AppTest.from_string('''import pandas as pd
from technical_scan import render_track_research
d=pd.DataFrame([("A","A","US","Alpha")],columns=["code","symbol","market","name"])
render_track_research(lambda k,e,v:k,d,(("US","2026-12-24"),))''',default_timeout=30)
        with patch("technical_scan.batch_research",side_effect=lambda c,t,f,progress=None,experiments=False:batch_research(c,t,f,fetch=Mock(return_value=frame),experiments=experiments)):
            app.run(); app.checkbox(key="research_experiments").uncheck().run(); app.button(key="run_batch_research").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),6)
            app.radio(key="research_track").set_value("long").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe[0].value),9)
            app.radio(key="research_track").set_value("mid").run()
            self.assertEqual(len(app.dataframe[0].value),9)
