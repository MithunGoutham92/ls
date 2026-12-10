import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ollama
import extraction
from memory_pipeline import check_claims


def response(content='{"ok": true}', reason="stop"):
    return SimpleNamespace(message=SimpleNamespace(content=content), done_reason=reason,
                           prompt_eval_count=50, eval_count=10)


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "calls.jsonl"
        self.log_patch = patch.object(extraction, "DIAGNOSTIC_LOG", self.path)
        self.log_patch.start()
        self.addCleanup(self.log_patch.stop)
        self.addCleanup(self.directory.cleanup)

    def records(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_real_sdk_serialized_size_matches_logged_wire_bytes(self):
        observed = []
        def intercept(*args, **kwargs):
            request = extraction.ollama._client.build_request("POST", "/api/chat", json=kwargs["json"])
            observed.append(len(request.content))
            return response()
        with patch.object(extraction.ollama, "_request", side_effect=intercept):
            extraction.chat_json("Synthetic system", {"private": "虚构-CANARY-SECRET"},
                extraction.object_schema({"ok": {"type": "boolean"}}), "llama3.2:latest", stage="fact_extraction", batch_index=2, batch_total=7)
        final = self.records()[-1]
        self.assertEqual(final["wire_bytes"], observed[0])
        self.assertEqual(final["num_ctx"], 16384)
        self.assertEqual(final["timeout_seconds"], 120)
        self.assertNotIn("CANARY", self.path.read_text())

    def test_http_failure_has_stage_and_status_without_server_body(self):
        error = ollama.ResponseError("private-CANARY failed to sample token", status_code=500)
        with patch.object(extraction.ollama, "chat", side_effect=error), patch("extraction.time.sleep"):
            with self.assertRaises(extraction.ModelCallError) as caught:
                extraction.chat_json("secret system", {"text": "private-CANARY"}, {}, "local",
                    stage="fact_extraction", batch_index=3, batch_total=8)
        failure = caught.exception
        self.assertIn("fact_extraction batch 3/8", str(failure))
        self.assertIn("ResponseError HTTP 500", str(failure))
        self.assertEqual(failure.metadata["error_code"], "sampling_failure")
        self.assertEqual(failure.metadata["attempt"], 2)
        self.assertNotIn("CANARY", str(failure))
        self.assertTrue(failure.__suppress_context__)
        self.assertIsNone(failure.__cause__)
        self.assertNotIn("CANARY", self.path.read_text())
        self.assertEqual(len([r for r in self.records() if r.get("status") == "failed"]), 2)

    def test_length_truncation_is_distinguished_from_transport_error(self):
        with patch.object(extraction.ollama, "chat", return_value=response('{"private":"CANARY', "length")):
            with self.assertRaises(extraction.ModelCallError) as caught:
                extraction.chat_json("system", {}, {}, "local", stage="final_validation", batch_index=2, batch_total=4)
        self.assertEqual(caught.exception.metadata["error_code"], "output_token_limit")
        self.assertEqual(caught.exception.metadata["exception_type"], "JSONDecodeError")
        self.assertNotIn("CANARY", self.path.read_text())

    def test_transient_retry_is_sequential_and_preserves_request(self):
        requests = []
        def call(**kwargs):
            requests.append(kwargs)
            if len(requests) == 1:
                raise ollama.ResponseError("temporary failure", status_code=503)
            return response()
        with patch.object(extraction.ollama, "chat", side_effect=call), patch("extraction.time.sleep"):
            answer = extraction.chat_json("system", {"text": "fictional"}, {}, "local", stage="translation")
        self.assertTrue(answer["ok"])
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], requests[1])

    def test_validation_array_is_bounded_by_input_batch(self):
        facts = [{"id": f"F{i}", "quote": "I plan to learn a tool.", "kind": "goal", "origin": "user_report",
                  "theme": "Tools", "timestamps": []} for i in range(1, 8)]
        sections = [{"heading": "Tools", "paragraphs": [{"sentences": [
            {"text": "The user plans to learn a tool.", "origin": "user_report", "fact_ids": [f["id"]]} for f in facts]}]}]
        sizes = []
        def call(system, payload, schema, model, **kwargs):
            size = len(payload["claims"])
            sizes.append(size)
            checks = schema["properties"]["checks"]
            self.assertEqual(checks["minItems"], size)
            self.assertEqual(checks["maxItems"], size)
            self.assertEqual(kwargs["stage"], "final_validation")
            return {"checks": [{"claim_id": c["claim_id"], "supported": True} for c in payload["claims"]]}
        with patch("memory_pipeline.chat_json", side_effect=call):
            result, rejected = check_claims(sections, facts, "Tools", "local", lambda _: None)
        self.assertEqual(sizes, [6, 1])
        self.assertEqual(rejected, 0)

    def test_ui_failure_identifies_batch_and_keeps_imported_evidence(self):
        from streamlit.testing.v1 import AppTest
        from workspace_test_support import isolated_workspace
        error = extraction.ModelCallError({"stage": "fact_extraction", "batch_index": 2, "batch_total": 5,
            "exception_type": "ResponseError", "http_status": 500, "error_code": "sampling_failure",
            "attempt": 2, "call_id": "unit-diagnostic"})
        app_file = Path(__file__).resolve().parents[1] / "app.py"
        with isolated_workspace(), patch("extraction_view.local_models", return_value=["unit-local"]), patch("extraction_view.build_memory", side_effect=error):
            app = AppTest.from_file(str(app_file)).run()
            next(b for b in app.button if b.label == "Load sample data").click().run()
            count = len(app.session_state["dataset"].sources)
            next(b for b in app.button if b.label == "Extract information").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state["dataset"].sources), count)
        self.assertNotIn("memory_result", app.session_state)
        self.assertTrue(any("fact_extraction batch 2/5" in e.value and "HTTP 500" in e.value for e in app.error))


if __name__ == "__main__":
    unittest.main()
