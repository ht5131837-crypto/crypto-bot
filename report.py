import os, csv, json, collections, time
from datetime import datetime
from zoneinfo import ZoneInfo

import feedparser
import requests
from google import genai

FEEDS = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://www.theblock.co/rss.xml",
]
COINS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"}
LOG_FILE = "log_tin.csv"
TRANSIENT_ERRORS = ("503", "500", "429", "UNAVAILABLE", "INTERNAL", "RESOURCE_EXHAUSTED")


def send(text):
    token = os.environ["TELEGRAM_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text[:4000]},
        timeout=20,
    )
    r.raise_for_status()


def call_gemini(client, prompt):
    # Thử lại khi Gemini quá tải (503) hoặc tạm hết lượt (429)
    for attempt in range(5):
        try:
            return client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={"response_mime_type": "application/json"},
            )
        except Exception as e:
            msg = str(e)
            is_transient = any(code in msg for code in TRANSIENT_ERRORS)
            if not is_transient or attempt == 4:
                raise
            wait = 30 * (2 ** attempt)
            print(f"Gemini lỗi tạm thời, thử lại sau {wait}s: {msg[:150]}")
            time.sleep(wait)


# 1. Lấy tiêu đề
titles = []
for url in FEEDS:
    titles += [e.title for e in feedparser.parse(url).entries]
numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(titles))

# 2. Gemini chấm điểm
prompt = f"""Bạn là chuyên gia phân tích thị trường crypto.
Với mỗi tiêu đề tin dưới đây, hãy xác định các coin bị ảnh hưởng rõ ràng trong danh sách BTC, ETH, SOL.
Chỉ đưa vào kết quả những tin có liên quan đến BTC, ETH hoặc SOL.
Với mỗi coin bị ảnh hưởng, chấm điểm từ -1 (rất tiêu cực) đến +1 (rất tích cực).
Giải thích ngắn gọn bằng tiếng Việt, tối đa 15 từ.

Trả về một mảng JSON, mỗi phần tử có dạng:
{{"id": số thứ tự của tin, "coin": "BTC", "score": 0.5, "reason": "..."}}

Tiêu đề:
{numbered}
"""
client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"].strip())
resp = call_gemini(client, prompt)
results = json.loads(resp.text)

# 3. Điểm trung bình theo coin
summary = collections.defaultdict(lambda: {"n": 0, "sum": 0.0})
for r in results:
    if r["coin"] in COINS:
        summary[r["coin"]]["n"] += 1
        summary[r["coin"]]["sum"] += float(r["score"])

# 4. Giá từ CoinGecko
prices = requests.get(
    "https://api.coingecko.com/api/v3/simple/price",
    params={"ids": ",".join(COINS.values()), "vs_currencies": "usd"},
    timeout=20,
).json()

# 5. Ghi log (giờ Đức)
now = datetime.now(ZoneInfo("Europe/Berlin"))
row = {"time": now.strftime("%Y-%m-%d %H:%M")}
for coin, cg_id in COINS.items():
    s = summary[coin]
    row[f"{coin}_n"] = s["n"]
    row[f"{coin}_score"] = round(s["sum"] / s["n"], 3) if s["n"] else ""
    row[f"{coin}_price"] = prices[cg_id]["usd"]

is_new = not os.path.exists(LOG_FILE)
with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(row))
    if is_new:
        w.writeheader()
    w.writerow(row)

# 6. Gửi Telegram
lines = [f"📊 Báo cáo {row['time']} (giờ Đức)"]
for coin in COINS:
    n = row[f"{coin}_n"]
    sc = row[f"{coin}_score"]
    price = row[f"{coin}_price"]
    sc_text = f"{sc:+.2f}" if sc != "" else "không có tin"
    lines.append(f"{coin}: {n} tin, điểm {sc_text}, giá {price} USD")

top = sorted(results, key=lambda r: abs(float(r["score"])), reverse=True)[:5]
if top:
    lines.append("\nTin nổi bật:")
    for r in top:
        i = int(r["id"])
        if 0 <= i < len(titles):
            lines.append(f"[{float(r['score']):+.1f}] {r['coin']}: {titles[i]}")

send("\n".join(lines))
print("Xong")
