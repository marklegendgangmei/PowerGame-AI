import unittest
from unittest.mock import patch

from services.conversation_gate import classify_intent
from services import research_service


class TestLatencyOptimizations(unittest.TestCase):

    @patch("services.conversation_gate.ask_ollama")
    @patch("services.conversation_gate.get_installed_models")
    def test_current_fact_routes_without_classifier_inference(
        self,
        get_installed_models,
        ask_ollama,
    ):
        result = classify_intent(
            "Who is the president of the US?"
        )

        self.assertEqual(result["intent"], "FACTUAL_RESEARCH")
        self.assertEqual(result["route"], "RESEARCH")
        self.assertEqual(
            result["method"],
            "DETERMINISTIC_CURRENT_FACT",
        )
        get_installed_models.assert_not_called()
        ask_ollama.assert_not_called()

    @patch.object(
        research_service,
        "MAX_RESEARCH_WINDOWS_PER_DOCUMENT",
        1,
    )
    @patch.object(
        research_service,
        "_extract_window_evidence",
        return_value=([], []),
    )
    @patch.object(
        research_service,
        "_build_records",
        return_value=[],
    )
    def test_omitted_webpage_windows_are_reported_as_partial(
        self,
        build_records,
        extract_window_evidence,
    ):
        document = {
            "url": "https://example.com/article",
            "title": "Test article",
            "content": "A" * 6000,
        }

        records, index = research_service._document_examination(
            "Test question",
            document,
            "qwen2.5:7b",
            "test-request",
            "S1",
        )

        self.assertEqual(records, [])
        self.assertGreater(index["total_windows"], 1)
        self.assertEqual(index["examined_windows"], 1)
        self.assertFalse(index["examination_complete"])
        self.assertTrue(index["unexamined_sections"])


if __name__ == "__main__":
    unittest.main()
