import unittest
import pandas as pd
from display_units import financial_display
class Display(unittest.TestCase):
    def test_compact_kr(self):
        d=pd.DataFrame({"sales":[5e12],"profit":[-5e10]})
        x,unit,dec=financial_display(d,True,lambda ko,en,vi:ko)
        self.assertEqual(unit,"조 원")
        self.assertEqual(x.sales.iloc[0],5)
        self.assertEqual(x.profit.iloc[0],-.05)
        self.assertEqual(d.sales.iloc[0],5e12)
    def test_compact_us(self):
        x,unit,_=financial_display(pd.DataFrame({"sales":[4e9]}),False,lambda ko,en,vi:en)
        self.assertEqual(unit,"B USD")
        self.assertEqual(x.sales.iloc[0],4)
