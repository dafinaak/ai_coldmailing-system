import re
import requests

from pipeline import host_limiter

def _sichtbarer_text(html: str) -> str:
    html = re.sub(r"(?s)<(script|style|noscript).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()

def fetch_text(url: str, max_zeichen: int = 5000) -> str:
    if not url:
        return ""
    try:
        # Through the one limiter of the process (10.12.2026): one request
        # at a time per web server, a pause in between, and two more tries
        # when the server only turned us away for the moment. The page
        # counts as unreadable only after the last try.
        antwort = host_limiter.shared().request(url, lambda: requests.get(
            url, timeout=15, headers={"User-Agent": "Mozilla/5.0 (Recherche)"}))
        antwort.raise_for_status()
        return _sichtbarer_text(antwort.text)[:max_zeichen]
    except requests.RequestException:
        return ""
