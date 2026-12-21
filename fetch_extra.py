import yfinance as yf
import json
import sys
import time
from datetime import datetime, timezone, timedelta
import traceback


def get_taiex():
    """抓取加權指數 (^TWII)。失敗回傳 None。"""
    ticker = yf.Ticker("^TWII")
    hist = ticker.history(period="5d")
    if hist.empty:
        raise ValueError("沒有取得資料")
    hist = hist.dropna(subset=["Close"])
    if hist.empty:
        raise ValueError("收盤欄位全是空值")

    latest = hist.iloc[-1]
    prev = hist.iloc[-2] if len(hist) >= 2 else latest

    price = round(float(latest["Close"]), 2)
    prev_close = round(float(prev["Close"]), 2)
    change = round(price - prev_close, 2)
    change_pct = round((change / prev_close) * 100, 2) if prev_close else 0

    # 這一筆資料屬於哪個交易日（不是檔案產生的時間）
    idx = hist.index[-1]
    data_date = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]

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
        "data_date": data_date,
    }


def sane(t):
    """基本檢查：不合理就不寫檔，保留上一份。"""
    try:
        p, pc, o, h, l = (t[k] for k in ("price", "prev_close", "open", "high", "low"))
        return (all(5000 < x < 100000 for x in (p, pc, o, h, l))
                and h >= max(o, p) - 1e-6 and l <= min(o, p) + 1e-6
                and abs(p / pc - 1) <= 0.10)
    except Exception:
        return False


def main():
    taipei = timezone(timedelta(hours=8))
    taiex = None
    for attempt in range(1, 4):
        try:
            t = get_taiex()
            if sane(t):
                taiex = t
                break
            print(f"第 {attempt} 次資料不合理：{t}")
        except Exception as e:
            print(f"第 {attempt} 次抓取加權指數失敗:", e)
            traceback.print_exc()
        time.sleep(5 * attempt)

    if taiex is None:
        # 失敗就不覆蓋 extra.json（保留上一份好資料），並讓這次執行顯示為失敗
        print("三次都失敗，不更新 extra.json")
        sys.exit(1)

    now = datetime.now(taipei)
    data = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at_iso": now.isoformat(),
        "source": "Yahoo Finance (^TWII)",
        "taiex": taiex,
    }

    with open("extra.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("已寫入 extra.json")
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
