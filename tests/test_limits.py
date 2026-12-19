import io
import os
import subprocess
import unittest
from unittest.mock import patch

from configs.app import AppConfig
from configs.llm import LLMSettings
from configs.embeddings import EmbeddingSettings
from evaluation.match_quality import document
from src.ingestion.loader import DOCX_CONTENT_TYPE, ResumeInputError
from src.ingestion.worker import extract, parse


class Limits(unittest.TestCase):
    def test_local_setup(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch.dict(LLMSettings.model_config, env_file=None):
                self.assertEqual(LLMSettings().OLLAMA_DEFAULT_MODEL, "gemma3:4b")
            with patch.dict(AppConfig.model_config, env_file=".env.example"):
                self.assertTrue(AppConfig().APP_NAME)
            with patch.dict(EmbeddingSettings.model_config, env_file=None):
                EmbeddingSettings()

    def test_thinking_parameter(self):
        from src.llm.ollama import OllamaProvider
        with patch.object(OllamaProvider, "_validate_connection"), patch("src.llm.ollama.ChatOllama") as chat:
            OllamaProvider(think=True)
            self.assertIs(chat.call_args.kwargs["reasoning"], True)

    def test_input_limits(self):
        with patch("src.ingestion.worker.MAX_FILE_BYTES", 1):
            with self.assertRaises(ResumeInputError):
                extract(io.BytesIO(b"ab"), DOCX_CONTENT_TYPE)
        with patch("src.ingestion.loader.MAX_XML_BYTES", 1):
            self.assertIn("expanded", parse(document("Python"), DOCX_CONTENT_TYPE)["error"])
        self.assertIn("16000", parse(document("a" * 16001), DOCX_CONTENT_TYPE)["error"])
        with patch("src.ingestion.worker.subprocess.run", side_effect=subprocess.TimeoutExpired("parse", 30)):
            with self.assertRaisesRegex(ResumeInputError, "timed out"):
                extract(io.BytesIO(b"data"), DOCX_CONTENT_TYPE)
