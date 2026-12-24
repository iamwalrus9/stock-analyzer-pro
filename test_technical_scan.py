import unittest
from unittest.mock import Mock
import pandas as pd
import numpy as np
from technical_scan import scan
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
