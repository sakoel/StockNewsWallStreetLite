"""Repairs missing days in Yahoo's daily prices. On Dec 22-23, 2026 Yahoo had no daily bar for Dec 22, so the CLOSE scan showed Dec 21 prices as if
they were Dec 22. Import this before using yf.download: any recent session that is missing (or mostly empty) is rebuilt from hourly bars."""
import pandas as pd, yfinance as yf

_real = yf.download


def _rebuild(d, tickers, kw):
    spy = _real('SPY', period='5d', interval='60m', progress=False, auto_adjust=False)
    have = {x.date() for x in d.index}
    days = [x for x in sorted({i.tz_convert('America/New_York').date() for i in spy.index}) if x >= min(have)]
    multi = isinstance(d.columns, pd.MultiIndex)
    tl = [tickers] if isinstance(tickers, str) and ' ' not in tickers and ',' not in tickers else tickers.replace(',', ' ').split() if isinstance(tickers, str) else list(tickers)
    for day in days:
        ts = pd.Timestamp(day)
        close = d.loc[ts, 'Close'] if ts in d.index else None
        if close is not None and (close.notna().mean() if hasattr(close, 'notna') else float(pd.notna(close))) >= 0.5:
            continue
        h = _real(tl, start=str(day), end=str(day + pd.Timedelta(days=1)), interval='60m', progress=False, auto_adjust=False)
        if h.empty:
            print('fillday: no hourly data for', day); continue
        agg = {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Adj Close': 'last', 'Volume': 'sum'}
        n = 0
        for col in d.columns:
            f, t = col if multi else (col, None)
            if f not in agg or f not in h.columns.get_level_values(0):
                src = 'Close' if f == 'Adj Close' else None
                if not src:
                    continue
            else:
                src = f
            x = h[src]
            x = (x[t] if t in x else None) if isinstance(x, pd.DataFrame) and t else x.iloc[:, 0] if isinstance(x, pd.DataFrame) else x
            if x is None or not x.notna().any():
                continue
            x = x.dropna(); d.loc[ts, col] = {'first': x.iloc[0], 'max': x.max(), 'min': x.min(), 'last': x.iloc[-1], 'sum': x.sum()}[agg[f]]; n += f == 'Close'
        print(f'fillday: rebuilt {day} from hourly bars for {n} tickers')
    return d.sort_index()


def download(tickers, *a, **kw):
    d = _real(tickers, *a, **kw)
    if kw.get('interval', '1d') != '1d' or d is None or d.empty:
        return d
    try:
        return _rebuild(d, tickers, kw)
    except Exception as e:
        print('fillday: could not repair', str(e)[:120])
        return d


yf.download = download
