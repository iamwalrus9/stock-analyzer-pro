"""Presentation only: never use displayed scales for model calculations."""
from html import escape
import math
import numpy as np
import pandas as pd
import streamlit as st

def money_scale(max_abs, kr, t):
    if kr:
        return (1e12,t("조 원","T KRW","nghìn tỷ KRW")) if max_abs>=1e12 else (1e8,t("억 원","100M KRW","100 triệu KRW"))
    return (1e9,t("십억 달러","B USD","tỷ USD")) if max_abs>=1e9 else (1e6,t("백만 달러","M USD","triệu USD"))

def financial_display(frame,kr,t):
    finite=frame.replace([np.inf,-np.inf],np.nan)
    maximum=finite.abs().max().max()
    scale,unit=money_scale(maximum if pd.notna(maximum) else 0,kr,t)
    # Keep small nonzero values visible even in the larger scale.
    out=finite/scale
    small=out.abs().where(out.ne(0)).min().min()
    decimals=min(4,max(1,math.ceil(-math.log10(small))+1)) if pd.notna(small) and small>0 else 1
    return out.round(decimals),unit,decimals

def table_unit(t,unit):
    title=t("단위","Units","Đơn vị")
    st.markdown(f'<div style="text-align:right;font-size:.82rem;opacity:.75;margin-bottom:4px">{escape(title)}: {escape(unit)}</div>',unsafe_allow_html=True)
