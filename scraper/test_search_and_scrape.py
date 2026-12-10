import unittest
from unittest.mock import MagicMock, call, patch

from .adapters.base import Article
from .search_and_scrape import main
from .search_discovery import DiscoveryOutcome, SearchSite


def site(source):
    return SearchSite(
        source=source,
        label=source,
        search_url="https://search.example.com/",
        article_domains=("example.com",),
        search=lambda *_: [],
    )


@patch("scraper.search_and_scrape.scrape_pending.main", return_value=0)
@patch("scraper.search_and_scrape.discover")
@patch("scraper.search_and_scrape.active_alert_terms", return_value=["term"])
@patch("scraper.search_and_scrape.SupabaseRest")
class SearchAndScrapeTests(unittest.TestCase):
    def test_finishes_each_site_before_starting_the_next(
        self, _supabase, _terms, discover, scrape
    ):
        order = MagicMock()
        def fake_discover(_db, s, _terms):
            order.discover(s.source)
            return DiscoveryOutcome(terms=1)

        def fake_scrape(source):
            order.scrape(source)
            return 0

        discover.side_effect = fake_discover
        scrape.side_effect = fake_scrape

        self.assertEqual(main([site("a"), site("b")]), 0)

        self.assertEqual(
            order.mock_calls,
            [call.discover("a"), call.scrape("a"), call.discover("b"), call.scrape("b")],
        )

    def test_one_failing_site_does_not_stop_the_others_or_fail_the_run(
        self, _supabase, _terms, discover, scrape
    ):
        discover.side_effect = [
            RuntimeError("blocked"),
            DiscoveryOutcome(found=1, inserted=1, terms=1),
        ]

        self.assertEqual(main([site("a"), site("b")]), 0)

        self.assertEqual(scrape.call_args_list, [call("a"), call("b")])

    def test_fails_when_every_site_fails(self, _supabase, _terms, discover, scrape):
        discover.return_value = DiscoveryOutcome(errors=["HTTP 405"], terms=1)

        self.assertEqual(main([site("a"), site("b")]), 1)
        self.assertEqual(scrape.call_count, 2)

    def test_extraction_failure_counts_against_the_site(
        self, _supabase, _terms, discover, scrape
    ):
        discover.return_value = DiscoveryOutcome(terms=1)
        scrape.return_value = 1

        self.assertEqual(main([site("a")]), 1)

    def test_fails_without_searching_if_alert_terms_cannot_load(
        self, _supabase, terms, discover, scrape
    ):
        terms.side_effect = RuntimeError("database down")

        self.assertEqual(main([site("a")]), 1)
        discover.assert_not_called()
        scrape.assert_not_called()


class PipelineIntegrationTests(unittest.TestCase):
    def test_discovers_and_extracts_top_30_into_new_tables(self):
        class FakeSupabase:
            def __init__(self):
                self.session = MagicMock()
                self.records = []
                self.articles = []
                self.tables = set()

            def find_existing(self, urls, source):
                return set()

            def find_pending_records(self, limit, source, method):
                return [row.copy() for row in self.records if row["processing_status"] == "pending"][:limit]

            def request(self, method, table, *, params=None, payload=None, prefer=None):
                self.tables.add(table)
                if method == "POST" and table == "china_email_alert_crawl_jobs":
                    return [{"id": "job"}]
                if method == "POST" and table == "china_email_alert_discovery_records":
                    for row in payload:
                        self.records.append({**row, "id": str(len(self.records))})
                    return payload
                if method == "POST" and table == "china_email_alert_articles":
                    self.articles.extend(payload)
                    return [{"id": str(len(self.articles))}]
                if method == "PATCH" and table == "china_email_alert_discovery_records":
                    record_id = params["id"].removeprefix("eq.")
                    next(row for row in self.records if row["id"] == record_id).update(payload)
                return []

        class FakeAdapter:
            def __init__(self, **kwargs):
                self.session = MagicMock()

            def _parse_article(self, url):
                return Article(headline="term headline", story_text="term full article", url=url)

        db = FakeSupabase()
        urls = [f"https://www.example.com/{number}.html" for number in range(35)]
        search_site = SearchSite(
            source="bjnews",
            label="Test",
            search_url="https://search.example.com/",
            article_domains=("example.com",),
            search=lambda _session, _term, _limit, _throttle: urls,
        )
        policy = MagicMock()
        policy.can_fetch.return_value = True
        with (
            patch("scraper.search_and_scrape.SupabaseRest", return_value=db),
            patch("scraper.search_and_scrape.active_alert_terms", return_value=["term"]),
            patch("scraper.scrape_pending.SupabaseRest", return_value=db),
            patch.dict("scraper.scrape_pending.SOURCE_ADAPTERS", {"bjnews": (FakeAdapter, "test", None)}),
            patch("scraper.rss_discovery.read_robots_policy", return_value=(policy, 0)),
            patch("scraper.rss_discovery.wait_for_crawl_delay"),
            patch.dict("os.environ", {"SEARCH_RESULTS_PER_TERM": ""}),
        ):
            self.assertEqual(main([search_site]), 0)

        self.assertEqual(len(db.records), 30)
        self.assertEqual(len(db.articles), 30)
        self.assertEqual([article["url"] for article in db.articles], urls[:30])
        self.assertTrue(all(row["processing_status"] == "processed" for row in db.records))
        self.assertEqual(db.tables, {
            "china_email_alert_crawl_jobs",
            "china_email_alert_discovery_records",
            "china_email_alert_articles",
        })


if __name__ == "__main__":
    unittest.main()
