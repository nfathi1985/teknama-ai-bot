import time

def summarize_with_gemini(title: str, summary: str, link: str, api_key: str) -> dict:
    client = genai.Client(api_key=api_key)
    prompt = f"""
یک پست تلگرام فارسی بسیار روان، غیرکلیکی و حرفه‌ای برای ایرانیان داخل و خارج کشور بنویس.
مطلب منبع:
عنوان: {title}
خلاصه: {summary[:1500]}
لینک: {link}

خروجی را دقیقاً به صورت JSON با کلیدهای زیر بده:
- "title": تیتر کوتاه و جذاب (حداکثر ۹۰ کاراکتر، بدون تگ HTML)
- "body": ۳ نکته کلیدی کوتاه با بولت "• " (بدون تگ HTML)
- "takeaway": یک خط کوتاه با عنوان "فایده برای مخاطب داخل و خارج: ..." (بدون تگ HTML)
"""
    delays = (3, 7, 15)
    for attempt, wait_sec in enumerate((*delays, None), start=1):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={"response_mime_type": "application/json"},
            )
            return json.loads(response.text)
        except Exception as exc:
            msg = str(exc)
            is_temp = any(code in msg for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
            if is_temp and wait_sec is not None:
                time.sleep(wait_sec)
                continue
            if is_temp:
                clean_summary = summary[:400].strip()
                return {
                    "title": title[:90] or "خبر هوش مصنوعی",
                    "body": f"• {clean_summary}" if clean_summary else "• جزئیات کامل در منبع خبر.",
                    "takeaway": "فایده برای مخاطب داخل و خارج: اطلاع سریع از به‌روزرسانی‌های هوش مصنوعی.",
                }
            raise

import hashlib
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import requests
from google import genai

SEEN_FILE = Path("seen_links.json")
DEFAULT_IMAGE_FILE = Path("assets/default.jpg")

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


def clean_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return raw
    drop_prefixes = ("utm_", "fbclid", "gclid", "igshid", "mc_cid", "mc_eid", "ref", "source")
    kept_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(drop_prefixes)
    ]
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(kept_query), "")
    )


def shorten_display_url(url: str) -> str:
    cleaned = clean_url(url)
    if not cleaned:
        return ""
    try:
        resp = requests.get(
            "https://is.gd/create.php",
            params={"format": "simple", "url": cleaned},
            timeout=8,
        )
        if resp.status_code == 200 and resp.text.startswith("http"):
            return resp.text.strip()
    except requests.RequestException:
        pass
    return cleaned


def extract_rss_image(entry) -> str | None:
    if hasattr(entry, "media_content") and entry.media_content:
        url = entry.media_content[0].get("url")
        if url:
            return clean_url(url)
    if hasattr(entry, "media_thumbnail") and entry.media_thumbnail:
        url = entry.media_thumbnail[0].get("url")
        if url:
            return clean_url(url)
    for link in getattr(entry, "links", []):
        if link.get("type", "").startswith("image/") and link.get("href"):
            return clean_url(link["href"])
    summary = getattr(entry, "summary", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', summary)
    return clean_url(match.group(1)) if match else None


def summarize_with_gemini(title: str, summary: str, link: str, api_key: str) -> dict:
    client = genai.Client(api_key=api_key)
    prompt = f"""
یک پست تلگرام فارسی بسیار روان، غیرکلیکی و حرفه‌ای برای ایرانیان داخل و خارج کشور بنویس.
مطلب منبع:
عنوان: {title}
خلاصه: {summary[:1500]}
لینک: {link}

خروجی را دقیقاً به صورت JSON با کلیدهای زیر بده:
- "title": تیتر کوتاه و جذاب (حداکثر ۹۰ کاراکتر، بدون تگ HTML)
- "body": ۳ نکته کلیدی کوتاه با بولت "• " (بدون تگ HTML)
- "takeaway": یک خط کوتاه با عنوان "فایده برای مخاطب داخل و خارج: ..." (بدون تگ HTML)
"""
    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    return json.loads(response.text)


def build_post_html(data: dict, fallback_title: str, source_url: str) -> str:
    raw_title = (data.get("title") or fallback_title or "خبر هوش مصنوعی").strip()
    raw_body = (data.get("body") or "").strip()
    raw_takeaway = (data.get("takeaway") or "").strip()

    safe_title = html.escape(raw_title)
    safe_body = html.escape(raw_body)
    safe_takeaway = html.escape(raw_takeaway)

    short_link = shorten_display_url(source_url)
    source_part = (
        f'🔗 <a href="{html.escape(short_link)}">منبع خبر</a>'
        if short_link
        else ""
    )

    sections = [f"<b>{safe_title}</b>"]
    if safe_body:
        sections.append(safe_body)
    if safe_takeaway:
        sections.append(f"<i>{safe_takeaway}</i>")
    if source_part:
        sections.append(source_part)

    return "\n\n".join(sections)


def send_telegram_post(
    token: str,
    chat_id: str,
    photo_url: str | None,
    caption_html: str,
) -> None:
    # ۱) تلاش با URL عکس RSS
    if photo_url and len(caption_html) <= 1024:
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={
                    "chat_id": chat_id,
                    "photo": photo_url,
                    "caption": caption_html,
                    "parse_mode": "HTML",
                },
                timeout=30,
            )
            if resp.status_code == 200:
                return
        except requests.RequestException:
            pass

    # ۲) تلاش با فایل پیش‌فرض محلی در مخزن
    if DEFAULT_IMAGE_FILE.exists() and len(caption_html) <= 1024:
        try:
            with DEFAULT_IMAGE_FILE.open("rb") as img_file:
                resp = requests.post(
                    f"https://api.telegram.org/bot{token}/sendPhoto",
                    data={
                        "chat_id": chat_id,
                        "caption": caption_html,
                        "parse_mode": "HTML",
                    },
                    files={"photo": (DEFAULT_IMAGE_FILE.name, img_file, "image/jpeg")},
                    timeout=30,
                )
            if resp.status_code == 200:
                return
        except requests.RequestException:
            pass

    # ۳) Fallback متنی
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={
            "chat_id": chat_id,
            "text": caption_html[:4096],
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=30,
    )
    resp.raise_for_status()


def main() -> None:
    gemini_key = os.environ["GEMINI_API_KEY"]
    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    tg_chat_id = os.environ["TELEGRAM_CHANNEL_ID"]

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
            post_html = build_post_html(data, title, link)
            photo_url = extract_rss_image(entry)

            send_telegram_post(tg_token, tg_chat_id, photo_url, post_html)
            seen.add(h)
            posted_count += 1
            break

    save_seen(seen)


if __name__ == "__main__":
    main()
