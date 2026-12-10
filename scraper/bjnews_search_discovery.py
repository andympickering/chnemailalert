"""Beijing News search results ordered by the publisher's date sort."""
import requests

from .rss_discovery import read_robots_policy
from .search_discovery import SEARCH_USER_AGENT, SearchSite, Throttle
from .urls import allowed_url


SEARCH_URL = "https://s.bjnews.com.cn/bjnews/getlist"
ARTICLE_DOMAINS = ("bjnews.com.cn",)


def search(
    session: requests.Session, term: str, limit: int, throttle: Throttle
) -> list[str]:
    throttle.wait()
    try:
        policy, delay = read_robots_policy(session, SEARCH_URL, SEARCH_USER_AGENT)
    except requests.RequestException as error:
        raise RuntimeError(
            f"Beijing News robots request failed: {type(error).__name__}"
        ) from error
    finally:
        throttle.mark()
    if not policy.can_fetch(SEARCH_USER_AGENT, SEARCH_URL):
        raise RuntimeError("Beijing News search is disallowed by robots.txt")
    throttle.delay_seconds = max(throttle.delay_seconds, delay)

    urls: list[str] = []
    page = 1
    while len(urls) < limit:
        throttle.wait()
        try:
            response = session.get(
                SEARCH_URL,
                params={"from": "bw", "page": page, "orderby": 1, "bwsk": term, "ft": 1},
                timeout=(15, 60),
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise RuntimeError(f"Beijing News search returned HTTP {response.status_code}")
            data = response.json()
        except requests.RequestException as error:
            raise RuntimeError(
                f"Beijing News search request failed: {type(error).__name__}"
            ) from error
        finally:
            throttle.mark()

        if not isinstance(data, dict) or data.get("status") is not True:
            raise ValueError("Invalid Beijing News search response")
        content = data.get("data")
        if not isinstance(content, dict):
            raise ValueError("Invalid Beijing News search results")
        results, total_pages = content.get("data"), content.get("total_page")
        if (
            not isinstance(results, list)
            or not isinstance(total_pages, int)
            or isinstance(total_pages, bool)
            or total_pages < 0
        ):
            raise ValueError("Invalid Beijing News search pagination")
        for result in results:
            if not isinstance(result, dict):
                raise ValueError("Invalid Beijing News search result")
            source = result.get("_source")
            detail = source.get("detail_url") if isinstance(source, dict) else None
            url = detail.get("pc_url") if isinstance(detail, dict) else None
            if not isinstance(url, str) or not allowed_url(url, ARTICLE_DOMAINS):
                raise ValueError("Beijing News search returned an invalid article URL")
            urls.append(url)
            if len(urls) >= limit:
                break
        if not results or page >= total_pages:
            break
        page += 1
    return urls


SITE = SearchSite(
    source="bjnews",
    label="Beijing News",
    search_url=SEARCH_URL,
    article_domains=ARTICLE_DOMAINS,
    search=search,
)
