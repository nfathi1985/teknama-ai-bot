import hashlib
import json
import os
import re
from pathlib import Path

import feedparser
import requests
from google import genai

SEEN_FILE = Path("seen_links.json")

RSS_FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://venturebeat.com/category/ai/feed/",
]


def load_seen() -> set[str]:
    if not SEEN_FILE.exists():
        return set()
    return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))


def save_seen(seen: set[str]) -> None:
    trimmed = list(seen)[-500:]
    SEEN_FILE.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")


def url_hash(url: str) -> str:
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()


def extract_rss_image(entry) -> str | None:
    if hasattr(entry, "media_content") and entry.media_content:
        url = entry.media_content[0].get("url")
        if url:
            return url
    if hasattr(entry, "media_thumbnail") and entry.media_thumbnail:
        url = entry.media_thumbnail[0].get("url")
        if url:
            return url
    for link in getattr(entry, "links", []):
        if link.get("type", "").startswith("image/") and link.get("href"):
            return link["href"]
    summary = getattr(entry, "summary", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', summary)
    return match.group(1) if match else None


def search_pexels_image(query: str, api_key: str | None) -> str | None:
    if not api_key:
        return None
    resp = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": api_key},
        params={"query": query, "per_page": 1, "orientation": "landscape"},
        timeout=20,
    )
    if resp.status_code != 200:
        return None
    photos = resp.json().get("photos", [])
    if not photos:
        return None
    return photos[0]["src"].get("large")


def summarize_with_gemini(title: str, summary: str, link: str, api_key: str) -> dict:
    client = genai.Client(api_key=api_key)
    prompt = f"""
یک پست تلگرام فارسی بسیار روان، غیرکلیکی و حرفه‌ای برای ایرانیان داخل و خارج کشور بنویس.
مطلب منبع:
عنوان: {title}
خلاصه: {summary[:1500]}
لینک: {link}

خروجی را دقیقاً به صورت JSON با کلیدهای زیر بده:
- "caption": متن پست (حداکثر ۸۵۰ کاراکتر؛ شامل تیتر جذاب، ۳ نکته کلیدی کوتاه با بولت، یک خط "فایده برای مخاطب داخل و خارج"، و ذکر منبع)
- "image_query": یک عبارت انگلیسی ۲ تا ۴ کلمه‌ای برای جستجوی عکس مرتبط در Pexels
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    return json.loads(response.text)


def send_telegram_photo(token: str, chat_id: str, photo_url: str | None, caption: str) -> None:
    caption = caption[:1024]
    if photo_url:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            data={"chat_id": chat_id, "photo": photo_url, "caption": caption},
            timeout=30,
        )
        if resp.status_code == 200:
            return

    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": caption, "disable_web_page_preview": False},
        timeout=30,
    )
    resp.raise_for_status()


def main() -> None:
    gemini_key = os.environ["GEMINI_API_KEY"]
    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    tg_chat_id = os.environ["TELEGRAM_CHANNEL_ID"]
    pexels_key = os.environ.get("PEXELS_API_KEY")

    seen = load_seen()
    posted_count = 0
    max_posts_per_run = 2

    for feed_url in RSS_FEEDS:
        if posted_count >= max_posts_per_run:
            break
        parsed = feedparser.parse(feed_url)
        for entry in parsed.entries[:5]:
            link = getattr(entry, "link", "").strip()
            if not link:
                continue
            h = url_hash(link)
            if h in seen:
                continue

            title = getattr(entry, "title", "").strip()
            summary = re.sub(r"<[^>]+>", " ", getattr(entry, "summary", "")).strip()

            data = summarize_with_gemini(title, summary, link, gemini_key)
            caption = f"{data['caption']}\n\n🔗 {link}"

            photo_url = extract_rss_image(entry) or search_pexels_image(
                data.get("image_query", "artificial intelligence technology"), pexels_key
            )

            send_telegram_photo(tg_token, tg_chat_id, photo_url, caption)
            seen.add(h)
            posted_count += 1
            break

    save_seen(seen)


if __name__ == "__main__":
    main()
