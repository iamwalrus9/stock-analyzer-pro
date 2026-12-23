"""Refresh the bundled listing directory, leaving the old file intact on failure."""
import gzip
import csv
import io
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

KIND = "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
NASDAQ = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt"


def directory(kr, us):
    listings = {}
    markets = {"유가": "KS", "코스닥": "KQ", "코넥스": "KN"}
    for row in BeautifulSoup(kr.decode("cp949"), "html.parser").select("tr"):
        cells = [c.get_text(strip=True) for c in row.select("td")]
        if len(cells) < 3:
            continue
        name, board, code = cells[:3]
        if board in markets and re.fullmatch("[A-Z0-9]{6}", code):
            listings[code] = (name, code + "." + markets[board])
    assert "005930" in listings and len(listings) > 2000
    for row in csv.DictReader(io.StringIO(us.decode("utf-8-sig")), delimiter="|"):
        if row["ETF"] != "N" or row["Test Issue"] != "N" or row["Nasdaq Traded"] != "Y":
            continue
        code = row["Symbol"]
        if re.fullmatch("[A-Z0-9.]+", code):
            listings[code] = (row["Security Name"], code.replace(".", "-"))
    assert "AAPL" in listings and len(listings) > 6000
    return listings


def download(url):
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return response.content


def save(rows):
    path = Path(__file__).with_name("listings.csv.gz")
    temp = path.with_suffix(".tmp")
    with gzip.open(temp,"wt", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows((k, *rows[k]) for k in sorted(rows))
    temp.replace(path)


if __name__ == "__main__":
    save(directory(download(KIND), download(NASDAQ)))
