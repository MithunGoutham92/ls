"""
LitScout Phase 2 main-program integration.

Run from the repository root:
    python3 main.py input.json
    python3 main.py input.json --output results.json

This program orchestrates the existing team modules. It does not reimplement them.
Input format is the request format in README.md: a list of objects containing
"question" and optional "papers".
"""

import argparse
import json
import sys
from pathlib import Path

from arxiv_api import extract_arxiv_id, search_arxiv, verify_recommended_papers
from llm.details import extract
from llm.explainer import explain
from llm.search import build_queries
from llm.screener import rank_papers
from llm.summarizer import summarize

DEFAULT_AUDIENCE = "a high school student"
SEARCH_LIMITS = (50, 100, 200)
MIN_SEARCH_PAPERS = 5
ANALYZE_TOP_N = 5


def load_requests(path):
    """Load and validate the JSON input format required by README.md."""
    try:
        payload = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ValueError(f"Input file not found: {path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid JSON at line {error.lineno}, column {error.colno}."
        ) from error

    requests = [payload] if isinstance(payload, dict) else payload
    if not isinstance(requests, list) or not requests:
        raise ValueError("Input must be a non-empty JSON object or list of objects.")

    validated = []
    for number, item in enumerate(requests, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Request {number} must be an object.")
        question = item.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"Request {number} needs a non-empty question.")
        papers = item.get("papers", [])
        if papers is None:
            papers = []
        if not isinstance(papers, list):
            raise ValueError(f"Request {number}: papers must be a list.")
        if not all(isinstance(p, (str, dict)) for p in papers):
            raise ValueError(f"Request {number}: each paper must be a DOI string or object.")
        validated.append({"question": question.strip(), "papers": papers})
    return validated


def paper_key(paper):
    """Normalize an arXiv identifier so different versions deduplicate."""
    if not isinstance(paper, dict):
        return None
    identifier = paper.get("arxiv_id") or paper.get("url")
    return extract_arxiv_id(identifier) if identifier else None


def merge_candidate_papers(search_results, verification_results):
    """Merge search and verified DOI papers, preserving their origins."""
    merged = {}

    def add(paper, source, doi=None):
        if not isinstance(paper, dict):
            return
        key = paper_key(paper)
        if not key:
            return
        if key not in merged:
            merged[key] = dict(paper)
            merged[key]["sources"] = []
            merged[key]["provided_dois"] = []
        record = merged[key]
        if source not in record["sources"]:
            record["sources"].append(source)
        if doi and doi not in record["provided_dois"]:
            record["provided_dois"].append(doi)

    for paper in search_results:
        add(paper, "arxiv_search")

    for result in verification_results:
        if result.get("status") != "verified" or not result.get("paper"):
            continue
        original = result.get("input")
        doi = original if isinstance(original, str) else (
            original.get("doi") or original.get("DOI")
            if isinstance(original, dict) else None
        )
        add(result["paper"], "user_recommended", doi)

    return list(merged.values())


def verify_user_papers(user_papers):
    """Use Lanyi's existing API function; distinguish API failure from broken DOI."""
    if not user_papers:
        return [], None
    try:
        return verify_recommended_papers(user_papers), None
    except Exception as error:
        return [], str(error)


def doi_value(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("doi") or item.get("DOI")
    return None


def build_doi_statuses(user_papers, verification_results, verification_error, ranking):
    """Report whether every user-supplied citation is real and relevant."""
    if verification_error:
        return [{
            "input": item,
            "doi": doi_value(item),
            "status": "verification_error",
            "message": "Could not contact arXiv; this is not being labelled broken. "
                       + verification_error,
        } for item in user_papers]

    ranked = {paper_key(p): p for p in ranking.get("ranked_papers", []) if paper_key(p)}
    excluded = {paper_key(p): p for p in ranking.get("excluded_papers", []) if paper_key(p)}
    statuses = []

    for result in verification_results:
        original = result.get("input")
        doi = doi_value(original)
        if result.get("status") != "verified" or not result.get("paper"):
            statuses.append({
                "input": original, "doi": doi, "status": "broken",
                "message": "No matching paper was found in the arXiv API.",
            })
            continue

        key = paper_key(result["paper"])
        if key in ranked:
            paper = ranked[key]
            statuses.append({
                "input": original, "doi": doi, "status": "real_and_relevant",
                "rank": paper.get("rank"), "title": paper.get("title"),
                "url": paper.get("url"), "reason": paper.get("reason"),
            })
        elif key in excluded:
            paper = excluded[key]
            statuses.append({
                "input": original, "doi": doi, "status": "real_but_irrelevant",
                "title": paper.get("title"), "url": paper.get("url"),
                "reason": paper.get("reason"),
            })
        else:
            statuses.append({
                "input": original, "doi": doi, "status": "screening_error",
                "title": result["paper"].get("title"),
                "message": "The DOI was verified, but no screening result was returned.",
            })
    return statuses


def analyze_paper(paper, audience):
    """Call the existing Details, Summarizer and Explainer functions."""
    text = paper["paper_text"]
    result, errors = {}, {}

    for name, function, args in (
        ("details", extract, (text,)),
        ("summary", summarize, (text,)),
        ("explanation", explain, (text, audience)),
    ):
        try:
            result[name] = function(*args)
        except Exception as error:
            errors[name] = str(error)

    if errors:
        result["errors"] = errors
    return result


def run_request(request, audience=DEFAULT_AUDIENCE):
    """Run Search -> arXiv -> DOI verification -> Ranking -> paper analysis."""
    question = request["question"]
    user_papers = request.get("papers", [])

    # 1. Lanyi's Search module generates 3–5 queries.
    queries = build_queries(question)
    if (not isinstance(queries, list) or not 3 <= len(queries) <= 5
            or not all(isinstance(q, str) and q.strip() for q in queries)):
        raise ValueError("Search must return 3–5 non-empty query strings.")

    # 2. Verify the user's recommended papers using the existing arXiv API.
    verification, verification_error = verify_user_papers(user_papers)

    # 3. Search for new papers. If fewer than five search-origin papers pass
    # screening, request a larger result set. No excluded paper is used as padding.
    search_results, ranking = [], None
    search_rounds = []

    for limit in SEARCH_LIMITS:
        search_results = search_arxiv(queries, max_results=limit)
        candidates = merge_candidate_papers(search_results, verification)

        # 4. Evan's function performs relevance screening and ranking.
        ranking = rank_papers(
            candidates,
            research_question=question,
            criteria="",
            top_k=None,       # retain every relevant user-recommended paper
            min_results=5,
        )

        ranked = ranking.get("ranked_papers", [])
        search_count = sum(
            "arxiv_search" in paper.get("sources", [])
            for paper in ranked
        )
        search_rounds.append({
            "requested_max_results": limit,
            "retrieved": len(search_results),
            "unique_candidates": len(candidates),
            "relevant_search_papers": search_count,
        })

        if search_count >= MIN_SEARCH_PAPERS:
            break
        if len(search_results) < limit:
            break

    if ranking is None:
        raise RuntimeError("Ranking did not run.")

    # 5. Analyze the top five ranked papers using the existing tools.
    output_papers = []
    for paper in ranking.get("ranked_papers", []):
        record = {
            "rank": paper.get("rank"),
            "arxiv_id": paper.get("arxiv_id"),
            "title": paper.get("title"),
            "authors": paper.get("authors", []),
            "published": paper.get("published"),
            "url": paper.get("url"),
            "why_read": paper.get("reason"),
            "ranking_score": paper.get("ranking_score"),
            "sources": paper.get("sources", []),
            "provided_dois": paper.get("provided_dois", []),
        }
        if isinstance(record["rank"], int) and record["rank"] <= ANALYZE_TOP_N:
            record["analysis"] = analyze_paper(paper, audience)
        else:
            record["analysis"] = None
        output_papers.append(record)

    # 6. Report every DOI supplied by the user.
    doi_checks = build_doi_statuses(
        user_papers, verification, verification_error, ranking
    )

    search_relevant_count = sum(
        "arxiv_search" in paper.get("sources", [])
        for paper in ranking.get("ranked_papers", [])
    )

    return {
        "question": question,
        "search_queries": queries,
        "search_rounds": search_rounds,
        "search_results_retrieved": len(search_results),
        "doi_checks": doi_checks,
        "ranked_papers": output_papers,
        "excluded_papers": [
            {"title": p.get("title"), "url": p.get("url"), "reason": p.get("reason")}
            for p in ranking.get("excluded_papers", [])
        ],
        "ranking_errors": ranking.get("errors", []),
        "duplicate_papers": ranking.get("duplicates", []),
        "ranking_method": ranking.get("ranking_method"),
        "total_relevant_papers": ranking.get("relevant_count", len(output_papers)),
        "search_relevant_papers": search_relevant_count,
        "meets_at_least_five_papers": len(output_papers) >= 5,
        "meets_five_search_papers": search_relevant_count >= 5,
    }


def main():
    parser = argparse.ArgumentParser(
        description="LitScout: arXiv search and evidence-based literature review."
    )
    parser.add_argument("input_json", nargs="?", help="README-format JSON input file.")
    parser.add_argument("--audience", default=DEFAULT_AUDIENCE)
    parser.add_argument("--output", help="Optional path to save the result JSON.")
    args = parser.parse_args()

    input_path = args.input_json or input("Path to input JSON file: ").strip()
    if not input_path:
        print("No input file was provided.", file=sys.stderr)
        return 2

    try:
        requests = load_requests(input_path)
        results = [run_request(item, args.audience) for item in requests]
    except Exception as error:
        print(f"LitScout could not complete the request: {error}", file=sys.stderr)
        return 1

    output = results[0] if len(results) == 1 else {"results": results}
    rendered = json.dumps(output, indent=2, ensure_ascii=False)

    if args.output:
        Path(args.output).expanduser().write_text(rendered + "\n", encoding="utf-8")
        print(f"Results saved to: {args.output}")
    else:
        print(rendered)



    if args.output:
        Path(args.output).expanduser().write_text(rendered + "\n", encoding="utf-8")
        print(f"Results saved to: {args.output}")
    else:
        print(rendered)

    for index, result in enumerate(results, start=1):
        prefix = f"Request {index}: " if len(results) > 1 else ""

        if result.get("meets_at_least_five_papers") is False:
            print(
                prefix + "WARNING: Fewer than five relevant papers were found.",
                file=sys.stderr
            )

        has_unusable_doi = any(
            item.get("status") in {"broken", "real_but_irrelevant"}
            for item in result.get("doi_checks", [])
        )

        if (
            has_unusable_doi
            and result.get("meets_five_search_papers") is False
        ):
            print(
                prefix + "WARNING: Fewer than five relevant papers came from independent search.",
                file=sys.stderr
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())



if __name__ == "__main__":
    raise SystemExit(main())
