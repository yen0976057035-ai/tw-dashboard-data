"""台股族群追蹤：抓證交所／櫃買中心近 66 個交易日，產生 sector/ 底下的資料檔。"""
import csv
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests

DAYS = 66
GROUPS = {
    "機器人": ["2049", "4576", "2359", "8374", "1590", "2464", "1597", "4540", "2395", "6188"],
    "資安": ["7765", "6690", "6214", "3029", "2480", "6112", "5410"],
    "半導體": ["2330", "2454", "2303", "3711", "2379", "3034", "3443", "3661", "2344", "2408", "3583", "6488", "5347", "3131"],
    "ABF": ["3037", "8046", "3189", "4958"],
}
OTC = ["6188", "6690", "5410", "6488", "5347", "3131"]
TWSE = "https://www.twse.com.tw/rwd/zh"
TPEX = "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes"
COMMON = re.compile(r"^[1-9]\d{3}$")
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0"


def get(url, pause):
    for attempt in range(1, 5):
        try:
            r = S.get(url, timeout=30)
            r.raise_for_status()
            j = r.json()
            time.sleep(pause)
            return j
        except Exception as e:
            print("retry", attempt, url, e)
            time.sleep(10 * attempt)
    raise RuntimeError("讀取失敗: " + url)


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return 0.0


def twse_day(d):
    """回傳 {代號: (收盤, 成交股數, 漲跌, 名稱, None)}；休市回傳 None。"""
    j = get(f"{TWSE}/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json", 2.5)
    for t in j.get("tables") or []:
        f = t.get("fields") or []
        if "證券代號" in f and t.get("data"):
            i = f.index
            out = {}
            for r in t["data"]:
                sign = str(r[i("漲跌(+/-)")])
                diff = num(r[i("漲跌價差")])
                ch = -diff if "-" in sign else diff if "+" in sign else 0.0
                out[r[i("證券代號")]] = (num(r[i("收盤價")]), num(r[i("成交股數")]), ch, r[i("證券名稱")].strip(), None)
            return out
    return None


def tpex_day(d):
    j = get(f"{TPEX}?date={d:%Y/%m/%d}&response=json", 1.5)
    t = (j.get("tables") or [None])[0]
    if j.get("date") != f"{d:%Y%m%d}" or not t or not t.get("data"):
        return None
    f = [x.strip() for x in t["fields"]]
    i = f.index
    return {
        r[i("代號")]: (num(r[i("收盤")]), num(r[i("成交股數")]), num(r[i("漲跌")]), r[i("名稱")].strip(), num(r[i("發行股數")]))
        for r in t["data"]
    }


def twse_shares(latest):
    for back in range(0, 8):
        d = latest - timedelta(days=back)
        j = get(f"{TWSE}/fund/MI_QFIIS?date={d:%Y%m%d}&selectType=ALLBUT0999&response=json", 2.5)
        if j.get("data"):
            f = j["fields"]
            c, s = f.index("證券代號"), f.index("發行股數")
            return {r[c]: num(r[s]) for r in j["data"]}
    raise RuntimeError("抓不到上市發行股數")


def taiex(dates):
    out = {}
    for month in sorted({(d.year, d.month) for d in dates}):
        j = get(f"{TWSE}/afterTrading/FMTQIK?date={month[0]}{month[1]:02d}01&response=json", 2.5)
        k = next(n for n, x in enumerate(j["fields"]) if "指數" in x)
        for r in j["data"]:
            y, m, d = r[0].split("/")
            out[date(int(y) + 1911, int(m), int(d))] = num(r[k])
    return [out[d] for d in dates]


def otc_history():
    """上櫃成分股的歷史收盤改用 Yahoo（櫃買網站連續查詢會擋 GitHub）。"""
    import yfinance as yf

    out = {}
    for code in OTC:
        h = yf.Ticker(code + ".TWO").history(period="6mo").dropna(subset=["Close"])
        if h.empty:
            raise RuntimeError("Yahoo 沒有資料: " + code)
        prev = None
        for ts, row in h.iterrows():
            close = float(row["Close"])
            if prev:
                out.setdefault(ts.date(), {})[code] = (close, 0.0, close - prev, code, None)
            prev = close
        time.sleep(1)
    return out


def collect(today):
    days, d, tries = [], today, 0
    while len(days) < DAYS and tries < 130:
        tries += 1
        if d.weekday() < 5:
            a = twse_day(d)
            if a:
                days.append((d, a))
        d -= timedelta(days=1)
    if len(days) < DAYS:
        raise RuntimeError(f"只抓到 {len(days)} 天")
    days.reverse()
    latest, rows = days[-1]
    b = tpex_day(latest)
    if not b:
        raise RuntimeError(f"櫃買 {latest} 資料還沒出來")
    hist = otc_history()
    out = [(d, {**hist.get(d, {}), **a}, set(OTC)) for d, a in days[:-1]]
    out.append((latest, {**b, **rows}, set(b)))
    return out


def series(days, code):
    """用每日漲跌還原的指數與日報酬（沒有成交的日子報酬記為 None）。"""
    v, idx, ret = 1.0, [], []
    for n, (_, rows, _) in enumerate(days):
        q = rows.get(code)
        r, ok = 0.0, False
        if q and q[0] > 0:
            ok = True
            if n > 0 and q[0] - q[2] > 0:
                r = q[2] / (q[0] - q[2])
        v *= 1 + r
        idx.append(v)
        if n > 0:
            ret.append(r if ok else None)
    return idx, ret


def pct(idx, k):
    return f"{(idx[-1] / idx[-1 - k] - 1) * 100:.1f}"


def price(x):
    return f"{x:g}"


def build(days, shares, index):
    dates = [d for d, _, _ in days]
    _, rows, otc = days[-1]
    shares = dict(shares)
    shares.update({c: rows[c][4] for c in otc if rows[c][4]})

    lines, stocks = {}, []
    for g, codes in GROUPS.items():
        data = {c: series(days, c) for c in codes}
        v, line = 100.0, [100.0]
        for n in range(len(days) - 1):
            rs = [data[c][1][n] for c in codes if data[c][1][n] is not None]
            v *= 1 + (sum(rs) / len(rs) if rs else 0)
            line.append(round(v, 1))
        lines[g] = line
        for c in codes:
            q = rows.get(c)
            if not q or q[0] <= 0:
                continue
            idx = data[c][0]
            above = lambda k: "上" if idx[-1] > sum(idx[-k:]) / k else "下"
            turn = f"{q[1] / shares[c] * 100:.2f}" if shares.get(c) else ""
            stocks.append([g, c, q[3], price(q[0]), pct(idx, 1), pct(idx, 5), pct(idx, 20), pct(idx, 60), above(20), above(60), turn])

    top = []
    for c, q in rows.items():
        close, vol, ch, name, _ = q
        if not COMMON.match(c) or not shares.get(c) or vol < 1_000_000 or close - ch <= 0 or close <= 0:
            continue
        top.append((vol / shares[c] * 100, c, name, "上櫃" if c in otc else "上市", close, ch / (close - ch) * 100, round(vol / 1000)))
    top.sort(reverse=True)

    groups = [["date", *GROUPS, "大盤"]]
    for n, d in enumerate(dates):
        groups.append([d.isoformat(), *(lines[g][n] for g in GROUPS), round(index[n] / index[0] * 100, 1)])
    turnover = [["rank", "code", "name", "market", "close", "d1", "turnover", "lots"]]
    for n, (t, c, name, market, close, d1, lots) in enumerate(top[:25]):
        turnover.append([n + 1, c, name, market, price(close), f"{d1:.2f}", f"{t:.2f}", lots])
    head = ["group", "code", "name", "close", "d1", "d5", "d20", "d60", "ma20", "ma60", "turnover"]
    return {"groups": groups, "stocks": [head, *stocks], "turnover": turnover}, dates[-1]


def main():
    today = datetime.now(timezone(timedelta(hours=8))).date()
    try:
        with open("sector/meta.json", encoding="utf-8") as f:
            have = json.load(f)["data_date"]
    except Exception:
        have = ""
    if have == today.isoformat():
        print("今天已經更新過")
        return
    days = collect(today)
    latest = days[-1][0]
    if latest.isoformat() <= have:
        print(f"沒有新資料（最新 {latest}）")
        return
    files, latest = build(days, twse_shares(latest), taiex([d for d, _, _ in days]))
    if len(files["stocks"]) < 30 or len(files["turnover"]) < 20:
        sys.exit("資料不完整，不寫檔")
    os.makedirs("sector", exist_ok=True)
    for name, table in files.items():
        with open(f"sector/{name}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(table)
    with open("sector/meta.json", "w", encoding="utf-8") as f:
        json.dump({"data_date": latest.isoformat()}, f)
    print("已寫入", latest)


if __name__ == "__main__":
    main()
