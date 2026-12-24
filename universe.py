"""Join exchange-qualified market snapshots to the bundled listing universe."""
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).parent
FIELDS = ("name close currency enterprise_value_current oper_income_fy total_revenue_fy net_income_fy "
          "total_equity_fq total_liabilities_fq return_on_equity_fq total_revenue_yoy_growth_fy "
          "net_income_yoy_growth_fy market_cap_basic total_debt_fq cash_n_equivalents_fq "
          "type time update_mode fiscal_period_fy sector").split()
KEYS = "code price currency ev operating revenue profit equity liabilities roe sales_growth profit_growth cap debt cash kind bar delay fy sector".split()


def directory():
    frame = pd.read_csv(ROOT / "listings.csv.gz", names=["code","name","symbol"],
                        dtype=str, keep_default_na=False)
    frame["market"] = np.where(frame.symbol.str.contains(".", regex=False), "KR", "US")
    return frame


def download(region):
    url=f"https://scanner.tradingview.com/{region}/scan"
    resp = requests.post(url,json={"columns": FIELDS, "range": [0, 30000]}, timeout=(5, 25))
    if resp.status_code in (400,422):
        # An optional sector column can be unavailable; retain old model but mark the gate missing.
        resp=requests.post(url,json={"columns":FIELDS[:-1],"range":[0,30000]},timeout=(5,25))
    resp.raise_for_status()
    payload = resp.json()
    if len(payload["data"]) != payload["totalCount"]:
        raise ValueError("Incomplete market response")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for item in payload["data"]:
        exchange, ticker = item["s"].split(":", 1)
        if exchange not in ("KRX","NASDAQ","NYSE","AMEX","CBOE","NYSEARCA","BATS"):
            continue
        row = dict(zip(KEYS, item["d"]))
        if ticker == row["code"]:
            rows.append(dict(row, exchange=exchange, checked=stamp))
    return pd.DataFrame(rows)


def match(base, source):
    data = source[~source.code.duplicated(keep=False)]
    return base.merge(data, on="code", how="left", validate="1:1")

