import json
import unittest
from unittest.mock import patch

from services import searxng_client


class FakeResponse:
    def __init__(self, payload, content_type="application/json; charset=utf-8"):
        self.body = json.dumps(payload).encode("utf-8")
        self.headers = {"Content-Type": content_type}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self.body[:limit]


class SearXNGClientTests(unittest.TestCase):
    def test_endpoint_appends_search_path(self):
        with patch.object(searxng_client, "SEARXNG_URL", "http://127.0.0.1:8080"):
            self.assertEqual(searxng_client._endpoint(), "http://127.0.0.1:8080/search")

    def test_endpoint_preserves_prefix_path(self):
        with patch.object(searxng_client, "SEARXNG_URL", "http://localhost:8080/searx"):
            self.assertEqual(searxng_client._endpoint(), "http://localhost:8080/searx/search")

    def test_search_posts_json_request_and_limits_results(self):
        payload = {"results": [
            {"title": "One", "url": "https://one.example/"},
            {"title": "Two", "url": "https://two.example/"},
        ]}
        with patch.object(searxng_client, "SEARXNG_URL", "http://127.0.0.1:8080"):
            with patch.object(
                searxng_client.urllib.request, "urlopen",
                return_value=FakeResponse(payload)
            ) as mocked:
                results = searxng_client.search("example query", max_results=1)
        self.assertEqual(len(results), 1)
        request = mocked.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "http://127.0.0.1:8080/search")
        self.assertIn(b"format=json", request.data)
        self.assertIn(b"q=example+query", request.data)

    def test_rejects_html_challenge_page(self):
        response = FakeResponse({"results": []}, content_type="text/html")
        with patch.object(searxng_client, "SEARXNG_URL", "http://127.0.0.1:8080"):
            with patch.object(searxng_client.urllib.request, "urlopen", return_value=response):
                with self.assertRaises(searxng_client.SearXNGError):
                    searxng_client.search("example")

    def test_403_explains_json_configuration(self):
        message = searxng_client._http_error_message(403, "Forbidden")
        self.assertIn("search.formats", message)
        self.assertIn("json", message)


if __name__ == "__main__":
    unittest.main()
