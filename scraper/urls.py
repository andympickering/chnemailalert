"""Publisher URL validation shared by discovery methods."""
from urllib.parse import urlsplit


def allowed_url(url: str, allowed_domains: tuple[str, ...]) -> bool:
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except ValueError:
        return False
    if parts.scheme.lower() not in ("http", "https") or not hostname:
        return False
    if parts.username or parts.password:
        return False
    host = hostname.lower()
    return any(
        host == domain or host.endswith("." + domain)
        for domain in allowed_domains
    )
