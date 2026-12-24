import unittest
from company_search import search_label
from markets import listings

class Search(unittest.TestCase):
    def test_examples_in_every_language(self):
        d=listings()
        for code,ko,en in [('035420','네이버','NAVER'),('120030','조선선재','Chosun Welding'),
                           ('005930','삼성전자','Samsung Electronics'),('MSFT','마이크로소프트','Microsoft')]:
            label=search_label(code,d)
            for part in (code,ko,en):
                self.assertIn(part,label)
    def test_all_listings(self):
        d=listings()
        self.assertEqual(len({search_label(c,d) for c in d}),len(d))
