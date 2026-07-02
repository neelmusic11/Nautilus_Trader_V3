import urllib.request, ssl, json, sys
import msgspec
from nautilus_trader.adapters.binance.futures.schemas.market import BinanceFuturesExchangeInfo, BinanceFuturesSymbolInfo
try:
    url="https://demo-fapi.binance.com/fapi/v1/exchangeInfo"
    raw=urllib.request.urlopen(url, timeout=20, context=ssl.create_default_context()).read()
    data=json.loads(raw)
    print("top-level keys:", sorted(data.keys()))
    print("num symbols:", len(data.get("symbols",[])))
    s0=data["symbols"][0]
    print("sample symbol keys:", sorted(s0.keys()))
    req=list(BinanceFuturesSymbolInfo.__struct_fields__)
    missing=[f for f in req if f not in s0]
    print("MISSING struct fields from real payload:", missing)
    try:
        msgspec.convert(data, BinanceFuturesExchangeInfo)
        print("RESULT: CONVERT OK -> fallback WOULD succeed (Scenario 1: sidecar-payload-specific)")
    except Exception as e:
        print("RESULT: CONVERT FAILED (Scenario 2 - fallback ALSO broken):", type(e).__name__, "::", str(e)[:400])
except Exception as outer:
    print("PROBE ERROR:", type(outer).__name__, "::", str(outer)[:300])
