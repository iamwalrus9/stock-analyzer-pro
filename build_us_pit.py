"""Offline reproducible pilot builder. Raw vendor prices and SEC files stay in cache.

Run: python build_us_pit.py /path/to/cache /path/to/output
Cache convention: each admitted ticker's Companyfacts JSON and historical
price CSV (Open/High/Low/Close/Adj Close/Stock Splits); fixed manifest in cache.
"""
import argparse
from pathlib import Path
import pandas as pd
from us_pit import run_pilot,results_summary


def build(cache,out):
    cache,out=Path(cache),Path(out)
    manifest=pd.read_csv(cache/"sp100_manifest.csv",dtype={"ticker":str})
    if len(manifest)!=100 or manifest.name.duplicated().any():
        raise ValueError("Historical pilot requires the frozen 100-name sample")
    trades,checks,coverage=run_pilot(cache,manifest)
    summary=results_summary(trades,coverage)
    for name,d in (("us_pit_snapshot.csv",summary),("us_pit_coverage.csv",coverage),
                   ("us_pit_trades.csv",trades)):
        d.to_csv(out/name,index=False,float_format="%.9f")
    # Report the independently attempted Dow pilot too, including zero results.
    dow,dowchecks,dowcov=run_pilot(cache)
    results_summary(dow,dowcov).to_csv(out/"us_pit_dow_snapshot.csv",index=False,float_format="%.9f")
    print(summary.to_string(index=False))
    print(coverage.status.value_counts().to_dict())
    print(checks.status.value_counts().to_dict())
    print("Dow:",len(dow),"completed trades")
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("cache");parser.add_argument("output")
    a=parser.parse_args();build(a.cache,a.output)
