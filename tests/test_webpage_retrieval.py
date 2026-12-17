import unittest
from unittest.mock import patch

from services import web_research_service


class WebpageRetrievalTests(unittest.TestCase):

    def test_cnn_edition_url_gets_same_publisher_host_fallback(self):
        urls = web_research_service._page_url_candidates(
            "https://edition.cnn.com/2026/12/17/politics/live-news/example"
        )
        self.assertEqual(len(urls), 2)
        self.assertEqual(
            urls[1],
            "https://www.cnn.com/2026/12/17/politics/live-news/example",
        )

    def test_non_cnn_url_is_not_rewritten(self):
        url = "https://example.com/article"
        self.assertEqual(
            web_research_service._page_url_candidates(url),
            [url],
        )

    @patch.object(
        web_research_service,
        "_fetch_page_response",
        side_effect=[
            ValueError("HTTP 403 Forbidden"),
            (
                "https://www.cnn.com/article",
                "text/plain; charset=utf-8",
                b"CNN article body",
            ),
        ],
    )
    def test_cnn_host_fallback_retrieves_same_publishers_page(self, fetch):
        with patch.object(
            web_research_service.trafilatura,
            "extract_metadata",
            return_value=None,
        ):
            result = web_research_service.read_webpage_content(
                "https://edition.cnn.com/article"
            )

        self.assertEqual(result["content"], "CNN article body")
        self.assertEqual(result["url"], "https://www.cnn.com/article")
        self.assertEqual(result["retrieval_attempts"], 2)
        self.assertEqual(fetch.call_count, 2)

    @patch.object(
        web_research_service,
        "_fetch_page_response",
        side_effect=ValueError("HTTP 403 Forbidden"),
    )
    def test_read_failure_reports_each_attempt(self, fetch):
        with self.assertRaisesRegex(
            ValueError,
            "edition.cnn.com.*HTTP 403.*www.cnn.com.*HTTP 403",
        ):
            web_research_service.read_webpage_content(
                "https://edition.cnn.com/article"
            )


if __name__ == "__main__":
    unittest.main()
