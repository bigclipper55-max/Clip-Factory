"""Reads your Google Sheets tracker (Post log + Campaign earnings tabs) for the
Analytics page."""
from __future__ import annotations

import io
import re
import urllib.parse
import urllib.request

import pandas as pd

from . import settings

POST_LOG = "Post log"
EARNINGS = "Campaign earnings"


def sheet_id(link: str) -> str:
    m = re.search(r"/d/([A-Za-z0-9_-]{20,})", link or "")
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{20,}", (link or "").strip()):
        return link.strip()
    raise ValueError("That doesn't look like a Google Sheets link.")


def _csv_url(sid: str, tab: str) -> str:
    return (f"https://docs.google.com/spreadsheets/d/{sid}/gviz/tq?tqx=out:csv&sheet="
            + urllib.parse.quote(tab))


def read_tab(link: str, tab: str) -> pd.DataFrame:
    """Download one tab as a table. The sheet must be shared as
    'Anyone with the link: Viewer'."""
    url = _csv_url(sheet_id(link), tab)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        import ssl

        import certifi  # Macs from python.org don't trust any certificates by default

        ctx = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
            raw = r.read().decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(
            "Couldn't open your sheet. In Google Sheets click Share, set General access to "
            "'Anyone with the link' (Viewer), then try again.") from e
    if raw.lstrip().startswith("<"):
        raise RuntimeError(
            "Google asked for a sign-in. In Google Sheets click Share, set General access to "
            "'Anyone with the link' (Viewer), then try again.")
    df = pd.read_csv(io.StringIO(raw))
    df.columns = [str(c).strip() for c in df.columns]
    return df.dropna(how="all")


def _num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.replace(r"[$,%\s]", "", regex=True),
                         errors="coerce").fillna(0)


def load_posts(link: str) -> pd.DataFrame:
    df = read_tab(link, POST_LOG)
    for col in ("Views", "Likes", "Comments", "Shares", "Followers gained"):
        if col in df:
            df[col] = _num(df[col])
    if "Date posted" in df:
        df["Date posted"] = pd.to_datetime(df["Date posted"], errors="coerce")
        df = df.dropna(subset=["Date posted"])
        df["Week"] = df["Date posted"].dt.to_period("W-SUN").dt.start_time
    if "Platform" in df:
        df["Platform"] = df["Platform"].fillna("Unknown").astype(str).str.strip()
    return df


def load_earnings(link: str) -> pd.DataFrame:
    df = read_tab(link, EARNINGS)
    for col in ("Views counted", "Pay per 1K views ($)", "Earned ($)"):
        if col in df:
            df[col] = _num(df[col])
    if "Earned ($)" in df and "Views counted" in df and "Pay per 1K views ($)" in df:
        missing = df["Earned ($)"] == 0
        df.loc[missing, "Earned ($)"] = df["Views counted"] / 1000 * df["Pay per 1K views ($)"]
    if "Date" in df:
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
        df["Week"] = df["Date"].dt.to_period("W-SUN").dt.start_time
    if "Paid out" in df:
        df["Paid out"] = df["Paid out"].astype(str).str.strip().str.lower().isin(
            ["yes", "y", "true", "paid", "✓", "x"])
    return df


def saved_link() -> str:
    return settings.load().get("sheet_link", "")
