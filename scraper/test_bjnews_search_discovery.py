import unittest
from unittest.mock import MagicMock, patch

from .bjnews_search_discovery import SEARCH_URL, search
from .search_discovery import Throttle


def response(urls, pages):
    result = MagicMock(status_code=200)
    result.json.return_value = {
        "status": True,
        "data": {
            "total_page": pages,
            "data": [
                {"_source": {"detail_url": {"pc_url": url}}} for url in urls
            ],
        },
    }
    return result


@patch("scraper.bjnews_search_discovery.read_robots_policy")
class BeijingNewsSearchTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.throttle = Throttle(0)

    def test_paginates_and_limits_results_to_30(self, robots):
        robots.return_value = (MagicMock(can_fetch=MagicMock(return_value=True)), 0)
        urls = [f"https://www.bjnews.com.cn/detail/{i}.html" for i in range(40)]
        self.session.get.side_effect = [response(urls[:20], 2), response(urls[20:], 2)]

        self.assertEqual(search(self.session, "term", 30, self.throttle), urls[:30])
        self.assertEqual(
            [call.kwargs["params"]["page"] for call in self.session.get.call_args_list],
            [1, 2],
        )
        self.assertEqual(self.session.get.call_args.kwargs["params"]["ft"], 1)

    def test_returns_fewer_when_publisher_has_fewer(self, robots):
        robots.return_value = (MagicMock(can_fetch=MagicMock(return_value=True)), 0)
        urls = ["https://www.bjnews.com.cn/detail/1.html"]
        self.session.get.return_value = response(urls, 1)
        self.assertEqual(search(self.session, "term", 30, self.throttle), urls)

    def test_disallowed_search_does_not_fetch_results(self, robots):
        robots.return_value = (MagicMock(can_fetch=MagicMock(return_value=False)), 0)
        with self.assertRaisesRegex(RuntimeError, "disallowed"):
            search(self.session, "term", 30, self.throttle)
        self.session.get.assert_not_called()
        robots.assert_called_once_with(self.session, SEARCH_URL, unittest.mock.ANY)

    def test_rejects_foreign_urls_and_invalid_pagination(self, robots):
        robots.return_value = (MagicMock(can_fetch=MagicMock(return_value=True)), 0)
        self.session.get.return_value = response(["https://example.com/a.html"], 1)
        with self.assertRaisesRegex(ValueError, "invalid article URL"):
            search(self.session, "term", 30, self.throttle)
        self.session.get.return_value = response([], True)
        with self.assertRaisesRegex(ValueError, "pagination"):
            search(self.session, "term", 30, self.throttle)

    def test_rejects_urls_with_credentials(self, robots):
        robots.return_value = (MagicMock(can_fetch=MagicMock(return_value=True)), 0)
        self.session.get.return_value = response(
            ["https://user:password@www.bjnews.com.cn/detail/1.html"], 1
        )
        with self.assertRaisesRegex(ValueError, "invalid article URL"):
            search(self.session, "term", 30, self.throttle)


if __name__ == "__main__":
    unittest.main()
