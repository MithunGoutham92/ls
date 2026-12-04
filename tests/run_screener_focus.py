"""Run optional local-model regression checks from the project folder.

Default: 30 fictional diagnostic cases aligned to Kai's research questions.
Use --cases tests/data/screener_kai_holdout.json for eight independent cases.
These are NOT Kai's original DOI papers. Only local Ollama is called.
Example: python -m tests.run_screener_focus --output /tmp/litscout-screener-results.json
"""
import argparse
import json
from pathlib import Path

from llm import screener

screen = screener.screen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cases", type=Path, default=Path(__file__).parent / "data" / "screener_kai_cases.json")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text())
    results = []
    for case in cases:
        try:
            answer = screen(case["paper_text"], case["research_question"], case["criteria"])
            result = dict(case, answer=answer, passed=answer["decision"] == case["expected"])
            key = (case["paper_text"], case["research_question"], case["criteria"])
            if hasattr(screener, "_assessment_key"):
                key = screener._assessment_key(*key)
            cached = getattr(screener, "_SCREEN_CACHE", {}).get(key)
            if cached is not None:
                result["assessment"] = json.loads(cached)
        except Exception as error:
            result = dict(case, passed=False, error=f"{type(error).__name__}: {error}")
        results.append(result)
        if not result["passed"]:
            print("FAIL",case["domain"],case["id"],result.get("answer",result.get("error")),flush=True)
    summary = {}
    for domain in dict.fromkeys(case["domain"] for case in cases):
        rows = [row for row in results if row["domain"] == domain]
        summary[domain] = {
            "passed": sum(row["passed"] for row in rows), "total": len(rows),
            "false_positives": sum(row["expected"] == "exclude" and row.get("answer",{}).get("decision") == "include" for row in rows),
            "false_negatives": sum(row["expected"] == "include" and row.get("answer",{}).get("decision") == "exclude" for row in rows),
            "errors": sum("error" in row for row in rows),
        }
        print(domain,summary[domain],flush=True)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({"fixture_type":"fictional offline regression; not Kai's original tests", "summary":summary,"results":results},indent=2)+"\n")
    return 0 if all(row["passed"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
