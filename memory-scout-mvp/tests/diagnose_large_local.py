"""Explicit live diagnostic with 10,494 synthetic excerpts, metadata-only logs.

Run: .venv/bin/python -B -u tests/diagnose_large_local.py --budgets 16000 32000 64000
No private files, prompts, model responses or transcript text are saved/logged.
"""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ollama._types import ChatRequest
import extraction
import memory_pipeline
from large_fixture import large_dataset
from live_helpers import assert_grounded


def stage_for(payload):
    if "sources" in payload:
        return "fact_extraction", len(payload["sources"])
    if "quotes" in payload:
        return "translation", len(payload["quotes"])
    if "claims" in payload:
        return "validation", len(payload["claims"])
    if "titles" in payload:
        return "heading_translation", len(payload["titles"])
    if "facts" in payload:
        return ("narrative_generation" if "language" in payload else "consolidation"), len(payload["facts"])
    return "query_expansion", 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budgets", type=int, nargs="+", default=[16000, 32000, 64000])
    parser.add_argument("--report", default="outputs/large-diagnostic-metadata.json")
    parser.add_argument("--quiet", action="store_true", help="Save all metadata but print only failures and summaries")
    parser.add_argument("--relevant", type=int, default=240, help="Number of topical synthetic excerpts within the fixed 10,494-record corpus")
    args = parser.parse_args()
    dataset = large_dataset(relevant=args.relevant)
    reports = []
    original = extraction.ollama.chat
    calls = []

    def observe(**kwargs):
        content = kwargs["messages"][-1]["content"]
        payload = json.loads(content)
        stage, items = stage_for(payload)
        wire = extraction.ollama._client.build_request("POST", "/api/chat", json=
            ChatRequest(**{**kwargs, "tools": kwargs.get("tools", [])}).model_dump(exclude_none=True))
        metadata = {"call": len(calls) + 1, "stage": stage, "items": items,
                    "user_json_bytes": len(content.encode()),
                    "system_bytes": len(kwargs["messages"][0]["content"].encode()),
                    "schema_bytes": len(json.dumps(kwargs["format"], ensure_ascii=False).encode()),
                    "wire_bytes": len(wire.content), "num_ctx": kwargs["options"]["num_ctx"],
                    "num_predict": kwargs["options"]["num_predict"]}
        calls.append(metadata)
        if not args.quiet:
            print(json.dumps({"request": metadata}), flush=True)
        start = time.monotonic()
        try:
            response = original(**kwargs)
            metadata.update(status="ok", seconds=round(time.monotonic()-start, 3),
                            prompt_tokens=response.prompt_eval_count, output_tokens=response.eval_count,
                            done_reason=response.done_reason, response_bytes=len(response.message.content.encode()))
            if not args.quiet:
                print(json.dumps({"response_metadata": metadata}), flush=True)
            return response
        except Exception as error:
            # Exact exception text is safe ONLY because this process constructs
            # all inputs synthetically. Production logging uses allowlists.
            metadata.update(status="error", seconds=round(time.monotonic()-start, 3),
                            error_type=type(error).__name__, http_status=getattr(error, "status_code", None),
                            synthetic_error=str(error)[:1500])
            print(json.dumps({"synthetic_failure": metadata}), flush=True)
            raise

    extraction.ollama.chat = observe
    try:
        for budget in args.budgets:
            calls = []
            start = time.monotonic()
            report = {"corpus_excerpts": len(dataset.sources), "synthetic_topical_excerpts": args.relevant, "budget": budget, "calls": calls}
            print(json.dumps({"run": {"corpus_excerpts": len(dataset.sources), "budget": budget}}), flush=True)
            try:
                result = memory_pipeline.build_memory(dataset.sources,
                    "Reconstruct my Orbit journal desktop app development, completed work, technical constraints, unresolved issues and next goals; distinguish AI suggestions from actual work.",
                    "llama3.2:latest", budget)
                assert_grounded(result, dataset)
                assert result["retrieval"]["searched_excerpts"] == 10494
                assert result["document"]
                assert not result["unused_fact_ids"]
                report.update(status="PASS", retrieval={k:v for k,v in result["retrieval"].items() if k != "expanded_queries"}, facts=len(result["facts"]),
                              themes=len(result["sections"]), source_based_clauses=result["validation"].get("source_based_rewrite_clauses", 0))
            except Exception as error:
                report.update(status="FAIL", failure_type=type(error).__name__)
                cause = error.__cause__
                if cause:
                    report["cause_type"] = type(cause).__name__
            report["seconds"] = round(time.monotonic()-start, 3)
            reports.append(report)
            summary = {k:v for k,v in report.items() if k not in ("calls", "retrieval")}
            print(json.dumps({"summary": summary}), flush=True)
            path = ROOT / args.report
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(reports, indent=2, ensure_ascii=False))
    finally:
        extraction.ollama.chat = original


if __name__ == "__main__":
    main()
