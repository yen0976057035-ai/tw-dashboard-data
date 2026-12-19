import yfinance as yf
import json
from datetime import datetime, timezone, timedelta
import traceback

def get_taiex():
    """抓取加權指數 (^TWII)"""
    try:
        ticker = yf.Ticker("^TWII")
        hist = ticker.history(period="5d")
        if hist.empty:
            raise ValueError("沒有取得資料")

        latest = hist.iloc[-1]
        prev = hist.iloc[-2] if len(hist) >= 2 else latest

        price = round(float(latest["Close"]), 2)
        prev_close = round(float(prev["Close"]), 2)
        change = round(price - prev_close, 2)
        change_pct = round((change / prev_close) * 100, 2) if prev_close else 0

        return {
            "symbol": "^TWII",
            "name": "加權指數",
            "price": price,
            "prev_close": prev_close,
            "change": change,
            "change_pct": change_pct,
            "open": round(float(latest["Open"]), 2),
            "high": round(float(latest["High"]), 2),
            "low": round(float(latest["Low"]), 2),
            "volume": int(latest["Volume"]) if "Volume" in latest else None,
        }
    except Exception as e:
        print("抓取加權指數失敗:", e)
        traceback.print_exc()
        return None

def main():
    taipei = timezone(timedelta(hours=8))
    now = datetime.now(taipei)

    data = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at_iso": now.isoformat(),
        "source": "Yahoo Finance (^TWII)",
        "taiex": get_taiex()
    }

    with open("extra.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("已寫入 extra.json")
    print(json.dumps(data, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
