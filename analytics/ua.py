"""Small user-agent parser: device type, browser and OS family. Good enough for dashboards."""
import re

BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|bingpreview|facebookexternalhit|embedly|quora link preview|"
    r"whatsapp|telegrambot|discordbot|preview|headless|lighthouse|pagespeed|gtmetrix|pingdom|"
    r"uptime|monitor|curl|wget|python-requests|httpclient|okhttp|go-http|axios|node-fetch",
    re.I,
)


def is_bot(ua: str) -> bool:
    return not ua or bool(BOT_RE.search(ua))


def parse_os(ua: str) -> str:
    u = ua
    if re.search(r"iPhone|iPad|iPod", u):
        return "iOS"
    if "Android" in u:
        return "Android"
    if "CrOS" in u:
        return "ChromeOS"
    if "Windows" in u:
        return "Windows"
    if "Macintosh" in u or "Mac OS X" in u:
        return "macOS"
    if "Linux" in u:
        return "Linux"
    return "Other"


def parse_browser(ua: str) -> str:
    u = ua
    checks = [
        (r"Edg(e|A|iOS)?/", "Edge"),
        (r"OPR/|Opera", "Opera"),
        (r"SamsungBrowser/", "Samsung Internet"),
        (r"UCBrowser/", "UC Browser"),
        (r"YaBrowser/", "Yandex"),
        (r"FxiOS/|Firefox/", "Firefox"),
        (r"CriOS/|Chrome/|Chromium/", "Chrome"),
        (r"Safari/", "Safari"),
    ]
    for pattern, name in checks:
        if re.search(pattern, u):
            return name
    return "Other"


def parse_device(ua: str, screen_width: int | None = None) -> str:
    u = ua
    if re.search(r"iPad|Tablet|PlayBook|Silk|Kindle", u) or ("Android" in u and "Mobile" not in u):
        return "tablet"
    if re.search(r"Mobi|iPhone|iPod|Android.*Mobile|Windows Phone", u):
        return "mobile"
    # iPadOS reports itself as a Mac: fall back to the screen width the page sent
    if screen_width and screen_width < 768:
        return "mobile"
    if screen_width and screen_width < 1024 and "Macintosh" in u:
        return "tablet"
    return "desktop"


def parse(ua: str, screen_width: int | None = None) -> dict:
    ua = ua or ""
    return {"device": parse_device(ua, screen_width), "browser": parse_browser(ua), "os": parse_os(ua)}
