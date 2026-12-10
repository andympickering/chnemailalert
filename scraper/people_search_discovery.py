"""People's Daily search with database-configured term exclusions."""
from urllib.parse import urlsplit

import requests

from .rss_discovery import SupabaseRest, read_robots_policy
from .search_discovery import SEARCH_USER_AGENT, SearchSite, Throttle, run_site
from .urls import allowed_url


SEARCH_URL = "http://search.people.cn/search-platform/front/search"
ARTICLE_DOMAINS = ("people.cn", "people.com.cn")
PAGE_SIZE = 10


def excluded_search_terms(supabase: SupabaseRest, terms: list[str]) -> set[str]:
    excluded = set()
    for term in terms:
        rows = supabase.request(
            "GET",
            "china_email_alert_people_search_exclusions",
            params={
                "select": "term",
                "term": SupabaseRest.in_filter([term]),
                "limit": "1",
            },
        )
        if not isinstance(rows, list) or len(rows) > 1:
            raise ValueError("Invalid People's Daily exclusion response")
        if rows:
            if not isinstance(rows[0], dict) or rows[0].get("term") != term:
                raise ValueError("Invalid People's Daily exclusion response")
            excluded.add(term)
    return excluded


def search(
    session: requests.Session, term: str, limit: int, throttle: Throttle
) -> list[str]:
    throttle.wait()
    try:
        policy, delay = read_robots_policy(session, SEARCH_URL, SEARCH_USER_AGENT)
    except requests.RequestException as error:
        raise RuntimeError(
            f"People's Daily robots request failed: {type(error).__name__}"
        ) from error
    finally:
        throttle.mark()
    if not policy.can_fetch(SEARCH_USER_AGENT, SEARCH_URL):
        raise RuntimeError("People's Daily search is disallowed by robots.txt")
    throttle.delay_seconds = max(throttle.delay_seconds, delay)

    urls: list[str] = []
    page = 1
    while len(urls) < limit:
        throttle.wait()
        try:
            response = session.post(
                SEARCH_URL,
                json={
                    "key": term,
                    "page": page,
                    "limit": min(PAGE_SIZE, limit - len(urls)),
                    "hasTitle": False,
                    "hasContent": True,
                    "sortType": 0,
                    "startTime": 0,
                    "endTime": 0,
                },
                timeout=(15, 60),
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise RuntimeError(
                    f"People's Daily search returned HTTP {response.status_code}"
                )
            data = response.json()
        except requests.RequestException as error:
            raise RuntimeError(
                f"People's Daily search request failed: {type(error).__name__}"
            ) from error
        finally:
            throttle.mark()

        if not isinstance(data, dict) or data.get("code") != "0":
            raise ValueError("Invalid People's Daily search response")
        content = data.get("data")
        if not isinstance(content, dict):
            raise ValueError("Invalid People's Daily search results")
        results, current, total_pages = (
            content.get("records"), content.get("current"), content.get("pages")
        )
        if (
            not isinstance(results, list)
            or type(current) is not int
            or current != page
            or type(total_pages) is not int
            or total_pages < 0
        ):
            raise ValueError("Invalid People's Daily search pagination")
        for result in results:
            url = result.get("url") if isinstance(result, dict) else None
            if (
                not isinstance(url, str)
                or not allowed_url(url, ARTICLE_DOMAINS)
                or not urlsplit(url).path.lower().endswith((".htm", ".html"))
            ):
                raise ValueError("People's Daily search returned an invalid article URL")
            urls.append(url)
            if len(urls) >= limit:
                break
        if not results or page >= total_pages:
            break
        page += 1
    return urls


SITE = SearchSite(
    source="people",
    label="People's Daily",
    search_url=SEARCH_URL,
    article_domains=ARTICLE_DOMAINS,
    search=search,
    excluded_terms=excluded_search_terms,
)


if __name__ == "__main__":
    raise SystemExit(run_site(SITE))
