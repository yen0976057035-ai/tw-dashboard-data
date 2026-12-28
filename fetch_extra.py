import yfinance as yf
import json
import sys
import time
from datetime import datetime, timezone, timedelta
import traceback


def carried_close(data_date):
    """上一個交易日的正式收盤 (close, date)。整天每次執行都要拿得到，所以會寫回 extra.json 的 last_close 欄位。"""
    try:
        with open("extra.json", encoding="utf-8") as f:
            old = json.load(f)
        t = old["taiex"]
        od = t.get("data_date")
        # 情況一：已存的是前一交易日 14:15 後抓到的正式收盤
        if od and od < data_date and old["updated_at"][11:16] >= "14:15":
            return round(float(t["price"]), 2), od
        # 情況二：當天稍後的執行，沿用本日第一次記下的 last_close
        lc = old.get("last_close")
        if lc and lc["date"] < data_date:
            return round(float(lc["close"]), 2), lc["date"]
    except Exception:
        pass
    return None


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

    # 這一筆資料屬於哪個交易日（不是檔案產生的時間）
    idx0 = hist.index[-1]
    dd = idx0.strftime("%Y-%m-%d") if hasattr(idx0, "strftime") else str(idx0)[:10]
    # Yahoo 有時漏掉前一天的日K，昨收會變成更早一天的收盤。
    # 以我們自己存下的「上一個交易日 14:15 後的正式收盤」為準。
    cc = carried_close(dd)
    # 若 Yahoo 的前一筆日期比我們存的還新，代表存的是舊資料，以 Yahoo 為準
    pidx = hist.index[-2] if len(hist) >= 2 else None
    pdd = pidx.strftime("%Y-%m-%d") if pidx is not None else ""
    if cc and pdd > cc[1]:
        cc = None
    if cc and abs(cc[0] - prev_close) > 0.02:
        print(f"昨收修正：Yahoo 給 {prev_close}，改用已存的 {cc[1]} 正式收盤 {cc[0]}")
        prev_close = cc[0]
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
        "_last_close": {"date": cc[1], "close": cc[0]} if cc else None,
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


def no_new_data(data_date, today):
    """Yahoo 給的不是今天的資料，且沒有比已存的新：不要覆蓋 extra.json。"""
    try:
        with open("extra.json", encoding="utf-8") as f:
            od = json.load(f)["taiex"].get("data_date")
    except Exception:
        return False
    return bool(od) and data_date != today and data_date <= od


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

    last_close = taiex.pop("_last_close", None)
    now = datetime.now(taipei)

    # 開盤初期 Yahoo 還停在前一天、或假日時，保留原檔（不改時間、不蓋掉前一天收盤）
    if no_new_data(taiex["data_date"], now.strftime("%Y-%m-%d")):
        print(f"沒有新資料（Yahoo 最新為 {taiex['data_date']}），不更新 extra.json")
        return
    data = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at_iso": now.isoformat(),
        "source": "Yahoo Finance (^TWII)",
        "taiex": taiex,
    }
    if last_close:
        data["last_close"] = last_close

    with open("extra.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("已寫入 extra.json")
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
