import os, csv, json, collections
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


def send(text):
    token = os.environ["TELEGRAM_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text[:4000]},
        timeout=20,
    )
    r.raise_for_status()


# 1. Lấy tiêu đề
titles = []
for url in FEEDS:
    titles += [e.title for e in feedparser.parse(url).entries]
numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(titles))

# 2. Gemini chấm điểm
prompt = f"""Bạn là chuyên gia phân tích thị trường crypto.
Với mỗi tiêu đề tin dưới đây, hãy xác định các coin bị ảnh hưởng rõ ràng trong danh sách BTC, ETH, SOL.
Chỉ đưa vào kết quả những tin có liên quan đến BTC, ETH hoặc SOL.
Với mỗi coin bị ảnh hưởng, chấm điểm từ -1
