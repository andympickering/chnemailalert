import unittest
from unittest.mock import MagicMock, patch

import requests

from .people_search_discovery import SEARCH_URL, SITE, excluded_search_terms, search
from .search_discovery import Throttle, discover


def response(urls, page, pages):
    result = MagicMock(status_code=200)
    result.json.return_value = {
        "code": "0",
        "data": {
            "records": [{"url": url} for url in urls],
            "current": page,
            "pages": pages,
        },
    }
    return result


class PeopleSearchTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.throttle = Throttle(0)
        self.robots = MagicMock()
        self.robots.can_fetch.return_value = True

    @patch("scraper.people_search_discovery.read_robots_policy")
    def test_paginates_30_results(self, robots):
        robots.return_value = (self.robots, 0)
        urls = [f"http://news.people.com.cn/n1/{number}.html" for number in range(35)]
        self.session.post.side_effect = [
            response(urls[:10], 1, 4),
            response(urls[10:20], 2, 4),
            response(urls[20:30], 3, 4),
        ]

        self.assertEqual(search(self.session, "public", 30, self.throttle), urls[:30])
        self.assertEqual(
            [call.kwargs["json"]["page"] for call in self.session.post.call_args_list],
            [1, 2, 3],
        )
        self.assertEqual(self.session.post.call_args.kwargs["json"]["key"], "public")
        self.assertEqual(self.session.post.call_args.args[0], SEARCH_URL)
        self.assertFalse(self.session.post.call_args.kwargs["allow_redirects"])

    @patch("scraper.people_search_discovery.read_robots_policy")
    def test_returns_fewer_when_publisher_has_fewer(self, robots):
        robots.return_value = (self.robots, 0)
        urls = ["https://www.people.com.cn/n1/1.html"]
        self.session.post.return_value = response(urls, 1, 1)
        self.assertEqual(search(self.session, "public", 30, self.throttle), urls)

    @patch("scraper.people_search_discovery.read_robots_policy")
    def test_disallowed_robots_prevents_search(self, robots):
        self.robots.can_fetch.return_value = False
        robots.return_value = (self.robots, 0)
        with self.assertRaisesRegex(RuntimeError, "disallowed"):
            search(self.session, "public", 30, self.throttle)
        self.session.post.assert_not_called()

    @patch("scraper.people_search_discovery.read_robots_policy")
    def test_rejects_bad_pagination_and_foreign_url(self, robots):
        robots.return_value = (self.robots, 0)
        self.session.post.return_value = response(["https://example.com/a.html"], 1, 1)
        with self.assertRaisesRegex(ValueError, "invalid article URL"):
            search(self.session, "public", 30, self.throttle)
        self.session.post.return_value = response([], 2, 2)
        with self.assertRaisesRegex(ValueError, "pagination"):
            search(self.session, "public", 30, self.throttle)

    @patch("scraper.people_search_discovery.read_robots_policy")
    def test_reports_http_and_connection_failures_without_request_details(self, robots):
        robots.return_value = (self.robots, 0)
        self.session.post.return_value = MagicMock(status_code=403)
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            search(self.session, "public", 30, self.throttle)
        self.session.post.side_effect = requests.ConnectionError("private details")
        with self.assertRaisesRegex(RuntimeError, "ConnectionError$"):
            search(self.session, "public", 30, self.throttle)

    def test_exclusion_lookup_escapes_special_characters_and_checks_each_term(self):
        db = MagicMock()
        db.request.side_effect = [[{"term": 'a,"b"'}], []]
        self.assertEqual(excluded_search_terms(db, ['a,"b"', "other"]), {'a,"b"'})
        self.assertEqual(db.request.call_args_list[0].kwargs["params"]["term"], r'in.("a,\"b\"")')
        self.assertEqual(db.request.call_args_list[1].kwargs["params"]["limit"], "1")

    def test_invalid_exclusion_response_fails_closed(self):
        db = MagicMock()
        for rows in (None, {}, [{"term": "different"}], [{"term": "x"}, {"term": "x"}]):
            with self.subTest(rows=rows):
                db.request.return_value = rows
                with self.assertRaisesRegex(ValueError, "exclusion response"):
                    excluded_search_terms(db, ["x"])

    @patch("scraper.people_search_discovery.read_robots_policy")
    @patch("scraper.search_discovery.requests.Session")
    def test_unlisted_term_is_searched_excluded_term_is_not_and_coverage_is_partial(
        self, session_class, robots
    ):
        robots.return_value = (self.robots, 0)
        session = session_class.return_value.__enter__.return_value
        session.post.return_value = response([], 1, 0)
        db = MagicMock()
        db.find_existing.return_value = set()
        db.request.side_effect = [[{"id": "job"}], [], [{"term": "private"}], []]

        outcome = discover(db, SITE, ["public", "private"], limit=30)

        self.assertEqual(session.post.call_count, 1)
        self.assertEqual(session.post.call_args.kwargs["json"]["key"], "public")
        self.assertEqual(len(outcome.errors), 1)
        self.assertEqual(db.request.call_args_list[-1].kwargs["payload"]["status"], "partial")

    @patch("scraper.people_search_discovery.read_robots_policy")
    @patch("scraper.search_discovery.requests.Session")
    def test_database_failure_prevents_all_publisher_requests(self, session_class, robots):
        db = MagicMock()
        db.request.side_effect = [[{"id": "job"}], [], RuntimeError("database down"), []]
        with self.assertRaisesRegex(RuntimeError, "database down"):
            discover(db, SITE, ["public", "private"], limit=30)
        robots.assert_not_called()
        session_class.assert_not_called()
        self.assertEqual(db.request.call_args_list[-1].kwargs["payload"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
