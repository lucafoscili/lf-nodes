# region Test Gemini API Node
import json
import os
import unittest
from unittest.mock import MagicMock, patch

import pytest
import torch

from modules.nodes.llm.gemini_api import LF_GeminiAPI, NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from modules.tests.common_mocks import mock_async_response, mock_gemini_response, mock_prompt_server
from modules.tests.nodes.llm.fake_proxy import FakeSession, logged, no_secrets
from modules.tests.run_node import run_node
from modules.tests.page import heard  # noqa: F401  (fixture)
from modules.utils.constants import Input
from modules.utils.helpers.conversion.tensor_to_base64 import tensor_to_base64


class TestGeminiNode(unittest.TestCase):
    """Test cases for LF_GeminiAPI node following TDD principles."""

    def setUp(self):
        """Set up test fixtures."""
        self.test_node_id = "test_node_123"

    def test_input_types_structure(self):
        """Test INPUT_TYPES returns correct structure."""
        inputs = LF_GeminiAPI.INPUT_TYPES()

        # Check required inputs
        self.assertIn("required", inputs)
        self.assertIn("prompt", inputs["required"])
        self.assertEqual(inputs["required"]["prompt"][1]["default"], "")

        # Check optional inputs
        self.assertIn("optional", inputs)
        self.assertIn("model", inputs["optional"])
        self.assertEqual(inputs["optional"]["model"][1]["default"], "gemini-2.5-image")
        self.assertIn("timeout", inputs["optional"])
        self.assertIn("ui_widget", inputs["optional"])

        # Check hidden inputs
        self.assertIn("hidden", inputs)
        self.assertIn("unique_id", inputs["hidden"])

    def test_input_types_validation(self):
        """Test INPUT_TYPES parameter validation."""
        inputs = LF_GeminiAPI.INPUT_TYPES()

        # Check timeout range
        timeout_config = inputs["optional"]["timeout"][1]
        self.assertEqual(timeout_config["default"], 60)

        # Check ui_widget type
        ui_widget_config = inputs["optional"]["ui_widget"][1]
        self.assertEqual(ui_widget_config["default"], "")

    def test_class_attributes(self):
        """Test class attributes are properly set."""
        self.assertEqual(LF_GeminiAPI.CATEGORY, "✨ LF Nodes/LLM")
        self.assertEqual(LF_GeminiAPI.FUNCTION, "EXECUTE_NORMALIZED_ASYNC")
        self.assertEqual(len(LF_GeminiAPI.OUTPUT_TOOLTIPS), 5)
        self.assertEqual(LF_GeminiAPI.RETURN_NAMES, ["text", "clean", "raw_json", "json", "image"])
        self.assertEqual(LF_GeminiAPI.RETURN_TYPES, [Input.STRING, Input.STRING, Input.JSON, Input.JSON, Input.IMAGE])

    def test_node_mappings(self):
        """Test node class and display name mappings."""
        self.assertIn("LF_GeminiAPI", NODE_CLASS_MAPPINGS)
        self.assertEqual(NODE_CLASS_MAPPINGS["LF_GeminiAPI"], LF_GeminiAPI)

        self.assertIn("LF_GeminiAPI", NODE_DISPLAY_NAME_MAPPINGS)
        self.assertEqual(NODE_DISPLAY_NAME_MAPPINGS["LF_GeminiAPI"], "Gemini API (Google)")

    @patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"})
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_empty_prompt_raises_error(self, mock_logger):
        """Test execute raises error for empty prompt."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        with self.assertRaises(ValueError) as context:
            run_node(LF_GeminiAPI, prompt="", node_id=self.test_node_id)

        self.assertIn("Prompt must not be empty", str(context.exception))
        mock_logger_instance.log.assert_called_with("Prompt must not be empty.")

    @patch('modules.nodes.llm._proxy.PromptServer')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_no_proxy_url_raises_error(self, mock_logger, mock_ps_class):
        """Test execute raises error when no proxy URL is configured."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        # Mock environment and PromptServer to return no proxy URL
        with patch.dict(os.environ, {}, clear=True):
            mock_ps_class.instance = None

            with self.assertRaises(ValueError) as context:
                run_node(LF_GeminiAPI, prompt="Test prompt", node_id=self.test_node_id)

            self.assertIn("No proxy URL configured", str(context.exception))
            mock_logger_instance.log.assert_called_with("No proxy URL configured. Set GEMINI_PROXY_URL environment variable or ensure PromptServer is running.")

    @patch('modules.nodes.llm.gemini_api.parse_gemini_json_output')  # 1st decorator
    @patch('modules.nodes.llm.gemini_api.clean_code_fences')        # 2nd decorator
    @patch('modules.nodes.llm.gemini_api.parse_gemini_response')    # 3rd decorator
    @patch('aiohttp.ClientSession')                              # 4th decorator
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')        # 5th decorator
    def test_execute_successful_request(self, mock_logger, mock_session_class, mock_parse_response, mock_clean_fences, mock_parse_json):
        """Test successful Gemini API request."""
        # Setup mocks
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        # Mock helper functions
        mock_parse_response.return_value = "Hello from Gemini!"
        mock_clean_fences.return_value = "Hello from Gemini!"
        mock_parse_json.return_value = ""

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        # Create mock Gemini response
        gemini_data = mock_gemini_response("Hello from Gemini!")
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        # Mock proxy URL
        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            result = run_node(LF_GeminiAPI, prompt="Hello",
                model="gemini-2.0-flash",
                node_id=self.test_node_id)

        # Verify result structure
        self.assertEqual(len(result), 5)
        self.assertIn("Hello from Gemini!", result[0])  # extracted text
        self.assertIn("Hello from Gemini!", result[1])  # clean text
        self.assertIsInstance(result[2], str)  # raw_json
        self.assertIsInstance(result[3], str)  # json_text

        # Verify request payload structure
        call_args = mock_session.post.call_args
        payload = call_args[1]['json']
        self.assertEqual(payload["model"], "gemini-2.0-flash")
        self.assertIn("contents", payload)
        self.assertEqual(len(payload["contents"]), 1)
        self.assertEqual(len(payload["contents"][0]["parts"]), 1)
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "Hello")

        # Verify logging
        mock_logger_instance.log.assert_any_call("Sending request...")
        mock_logger_instance.log.assert_any_call("Request completed successfully.")

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_json_response_error(self, mock_logger, mock_session_class):
        """Test handling of non-JSON response."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        # Create mock response that fails JSON parsing
        mock_response = mock_async_response(
            status=200,
            text="Plain text response"
            # No json_data provided, so json() will raise exception
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            result = run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        # Every branch must honor the node's five declared outputs.
        self.assertEqual(len(result), 5)
        self.assertEqual(result[0], "Plain text response")
        self.assertEqual(result[1], "Plain text response")
        parsed_wrapper = json.loads(result[2])
        self.assertEqual(parsed_wrapper["body"], "Plain text response")
        self.assertEqual(parsed_wrapper["lf_http_status"], 200)
        self.assertEqual(result[3], "")
        self.assertIsNone(result[4])

        mock_logger_instance.log.assert_called_with("Failed to parse JSON response.")

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_non_success_json_honors_all_declared_outputs(
        self,
        mock_logger,
        mock_session_class,
    ):
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session
        response_data = {"error": {"message": "rate limited"}}
        mock_response = mock_async_response(
            status=429,
            text=json.dumps(response_data),
            json_data=response_data,
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            result = run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        self.assertEqual(len(result), 5)
        self.assertEqual(result[0], json.dumps(response_data))
        self.assertEqual(result[1], json.dumps(response_data))
        wrapper = json.loads(result[2])
        self.assertEqual(wrapper["body"], response_data)
        self.assertEqual(wrapper["lf_http_status"], 429)
        self.assertEqual(result[3], "")
        self.assertIsNone(result[4])
        mock_logger_instance.log.assert_any_call(
            f"Error from Gemini API: 429 {json.dumps(response_data)}"
        )

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_with_proxy_secret(self, mock_logger, mock_session_class):
        """Test request includes proxy secret when available."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        gemini_data = {
            "candidates": [{
                "content": {
                    "parts": [{"text": "OK"}]
                }
            }]
        }
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            with patch('modules.nodes.llm._proxy.read_secret') as mock_read_secret:
                mock_read_secret.return_value = "test_secret"
                run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        # Verify headers include secret
        call_args = mock_session.post.call_args
        headers = call_args[1]['headers']
        self.assertEqual(headers["X-LF-Proxy-Secret"], "test_secret")

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_default_parameters(self, mock_logger, mock_session_class):
        """Test execute uses default parameters when not provided."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        gemini_data = {
            "candidates": [{
                "content": {
                    "parts": [{"text": "OK"}]
                }
            }]
        }
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        # Verify default values
        call_args = mock_session.post.call_args
        payload = call_args[1]['json']
        self.assertEqual(payload["model"], "gemini-2.5-flash-image")

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_custom_timeout(self, mock_logger, mock_session_class):
        """Test execute respects custom timeout parameter."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        gemini_data = {
            "candidates": [{
                "content": {
                    "parts": [{"text": "OK"}]
                }
            }]
        }
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch.dict(os.environ, {"GEMINI_PROXY_URL": "http://test-proxy.com"}):
            run_node(LF_GeminiAPI, prompt="Test", timeout=120, node_id=self.test_node_id)

        # Verify timeout is passed to aiohttp
        call_args = mock_session.post.call_args
        self.assertEqual(call_args[1]['timeout'], 120)

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm._proxy.PromptServer')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_promptserver_proxy_url(self, mock_logger, mock_ps_class, mock_session_class):
        """Test proxy URL construction from PromptServer."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        gemini_data = {
            "candidates": [{
                "content": {
                    "parts": [{"text": "OK"}]
                }
            }]
        }
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        # Mock PromptServer instance
        mock_ps_instance = mock_prompt_server("127.0.0.1", 8188)
        mock_ps_class.instance = mock_ps_instance

        # Clear GEMINI_PROXY_URL to test PromptServer fallback
        with patch.dict(os.environ, {}, clear=True):
            run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        # Verify correct proxy URL was used
        call_args = mock_session.post.call_args
        expected_url = "http://127.0.0.1:8188/lf-nodes/proxy/gemini"
        self.assertEqual(call_args[0][0], expected_url)

    @patch('aiohttp.ClientSession')
    @patch('modules.nodes.llm._proxy.PromptServer')
    @patch('modules.nodes.llm.gemini_api.create_ui_logger')
    def test_execute_dev_env_proxy_url(self, mock_logger, mock_ps_class, mock_session_class):
        """Test proxy URL construction in dev environment."""
        mock_logger_instance = MagicMock()
        mock_logger.return_value = mock_logger_instance

        mock_session = MagicMock()
        mock_session_class.return_value.__aenter__.return_value = mock_session

        gemini_data = {
            "candidates": [{
                "content": {
                    "parts": [{"text": "OK"}]
                }
            }]
        }
        mock_response = mock_async_response(
            status=200,
            text=json.dumps(gemini_data),
            json_data=gemini_data
        )
        mock_session.post.return_value.__aenter__.return_value = mock_response

        # Mock dev environment
        with patch.dict(os.environ, {"DEV_ENV": "1"}):
            mock_ps_class.instance = None  # No PromptServer instance

            run_node(LF_GeminiAPI, prompt="Test", node_id=self.test_node_id)

        # Verify dev proxy URL was used
        call_args = mock_session.post.call_args
        expected_url = "http://localhost:8080/lf-nodes/proxy/gemini"
        self.assertEqual(call_args[0][0], expected_url)


def test_gemini_gives_and_sends_text_and_picture(monkeypatch, heard):
    no_secrets(monkeypatch)
    monkeypatch.setenv("GEMINI_PROXY_URL", "http://test-proxy.com")
    monkeypatch.setenv("LF_PROXY_SECRET", "shared-secret")
    data = {"candidates": [{"content": {"parts": [
        {"text": "Let me look.", "thought": True}, {"text": "A "}, {"text": "cat."}]}, "note": "è"}]}
    session = FakeSession(data)
    image = torch.cat((torch.zeros((1, 2, 2, 3)), torch.ones((1, 2, 2, 3))))

    result = run_node(LF_GeminiAPI, node_id="9", prompt="Hello", image=image, _test_session=session)

    assert session.sent == [("http://test-proxy.com", {
        "headers": {"Content-Type": "application/json", "X-LF-Proxy-Secret": "shared-secret"},
        "json": {"contents": [{"parts": [{"text": "Hello"}, {"inline_data": {
            "mime_type": "image/jpeg", "data": tensor_to_base64(image)}}]}],
            # Not the model the widget starts with (gemini-2.5-image): the node's own fallback.
            "model": "gemini-2.5-flash-image"},
        "timeout": 60,
    })]
    answered = {**data, "lf_http_status": 200}
    assert result[:4] == ("A cat.", "A cat.", json.dumps(answered, ensure_ascii=False), "")
    assert result[4] is image
    assert heard == logged("lf-geminiapi", "9", "Sending request...", "Received response with status 200.",
                           "Request completed successfully.")


@pytest.mark.parametrize("status, data, body, wrapped, lines", [
    (503, {"error": "busy"}, '{"error": "busy"}', {"error": "busy"},
     ("Received response with status 503.", 'Error from Gemini API: 503 {"error": "busy"}')),
    (502, Exception("no JSON"), "<html>", "<html>", ("Failed to parse JSON response.",)),
])
def test_gemini_failures_hand_on_the_reply_and_the_input_picture(monkeypatch, heard, status, data, body, wrapped, lines):
    monkeypatch.setenv("GEMINI_PROXY_URL", "http://test-proxy.com")
    image = torch.zeros((1, 2, 2, 3))

    result = run_node(LF_GeminiAPI, prompt="Hello", image=image, _test_session=FakeSession(data, status, body))

    assert result[:4] == (body, body, json.dumps({"body": wrapped, "lf_http_status": status}), "")
    assert result[4] is image
    assert heard == logged("lf-geminiapi", "1", "Sending request...", *lines)


def test_gemini_reply_without_an_answer_gives_no_text_and_says_so(monkeypatch, heard):
    monkeypatch.setenv("GEMINI_PROXY_URL", "http://test-proxy.com")
    data = {"promptFeedback": {"blockReason": "SAFETY"}}

    result = run_node(LF_GeminiAPI, prompt="Hello", _test_session=FakeSession(data))

    assert result == ("", "", json.dumps({**data, "lf_http_status": 200}), "", None)
    assert heard == logged("lf-geminiapi", "1", "Sending request...", "Received response with status 200.",
                           "The reply holds no text and no picture. raw_json has all of it.")


@pytest.mark.parametrize("key", ["inlineData", "inline_data"])  # the API's spelling, and a request's
def test_gemini_hands_on_the_picture_the_reply_holds(monkeypatch, heard, key):
    monkeypatch.setenv("GEMINI_PROXY_URL", "http://test-proxy.com")
    white = tensor_to_base64(torch.ones((1, 2, 3, 3)))
    data = {"candidates": [{"content": {"parts": [{key: {"data": white}}]}}]}
    session = FakeSession(data)

    result = run_node(LF_GeminiAPI, prompt="Hello", model="mine", timeout="7", _test_session=session)

    assert session.sent[0][1]["json"] == {"contents": [{"parts": [{"text": "Hello"}]}], "model": "mine"}
    assert session.sent[0][1]["timeout"] == 7
    assert torch.equal(result[4], torch.ones((1, 2, 3, 3)))
    assert result[0] == ""  # the picture's bytes are no text

if __name__ == '__main__':
    unittest.main()

# endregion
