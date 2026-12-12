from collections import Counter
import argparse
import inspect
import json
import re

from llm.arxiv_api import find_papers
from llm.clarifier import clarify_question
from llm.details import extract
from llm.explainer import explain
from llm.rank import grade_papers
from llm.screener import screen
from llm.search import build_queries, fallback_query
from llm.summarizer import summarize
import llm.verifier as verifier_module


# Pipeline settings: keep at most five final papers and cap API candidates to control runtime.
AUDIENCE = "a new student in a research lab"
TOP_N = 5
MIN_RELEVANCE = 50
MAX_SEARCH_ROUNDS = 4
MAX_PER_QUERY = 8
MAX_FOLLOW_UP_QUERIES = 3
MAX_CANDIDATES_TOTAL = 88


def progress(message, started=None):
    # Flush immediately so users can see which pipeline stage is running.
    # The started parameter is retained for compatibility; elapsed time is not displayed.
    print(f"[LitScout] {message}", flush=True)


def _follow_up_queries(question, tried, page_offsets, accepted, rejection_reasons, warnings):
    # Reserve a spot for a query that has already found relevant papers.
    productive = [query for query in tried if accepted[query] and page_offsets.get(query)]
    productive.sort(key=lambda query: -accepted[query])
    queries = productive[:1]
    try:
        alternatives = build_queries(
            question, earlier_queries=tried, rejection_reasons=rejection_reasons
        )
    except ValueError as error:
        warnings.append(f"Follow-up keyword generation failed ({error}).")
        alternatives = [" ".join(query.split()[:-1]) for query in tried if len(query.split()) > 2]

    tried_keys = {tuple(sorted(query.split())) for query in tried}
    for query in alternatives:
        key = tuple(sorted(query.split()))
        if key not in tried_keys:
            queries.append(query)
            tried_keys.add(key)
        if len(queries) == MAX_FOLLOW_UP_QUERIES:
            return queries

    # If no new wording is available, try another page of a non-exhausted search.
    queries.extend(
        query for query in tried
        if page_offsets.get(query) and query not in queries
    )
    return queries[:MAX_FOLLOW_UP_QUERIES]


def _safe_text(value):
    return value if isinstance(value, str) else ""


def _entry_label(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("doi") or entry.get("title") or "(citation)"
    return "(invalid citation)"


def _call_verifier(entry, question, criteria):
    function = next((getattr(verifier_module, name) for name in
                     ("check_citation", "verify_citation", "verify_doi", "verify")
                     if callable(getattr(verifier_module, name, None))), None)
    if function is None:
        raise AttributeError("No supported verifier function exists in llm.verifier.")

    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        parameters = {}

    doi = entry.get("doi") if isinstance(entry, dict) else entry
    values = {
        "entry": entry, "citation": entry, "reference": entry,
        "user_citation": entry, "paper_citation": entry, "user_input": entry,
        "doi": doi, "research_question": question, "question": question,
        "criteria": criteria,
    }
    if parameters:
        kwargs = {name: values[name] for name in parameters if name in values}
        required = [p for p in parameters.values()
                    if p.default is inspect.Parameter.empty
                    and p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                   inspect.Parameter.KEYWORD_ONLY)]
        if all(p.name in kwargs for p in required):
            return function(**kwargs)
    try:
        return function(entry, question, criteria)
    except TypeError:
        return function(entry)


def _normalize_check(entry, result):
    if not isinstance(result, dict):
        return {
            "doi": _entry_label(entry), "status": "unchecked",
            "message": "Verifier returned an unsupported result.",
            "mismatches": [], "paper": None, "rank": None,
        }
    result.setdefault("doi", _entry_label(entry))
    result.setdefault("status", "unchecked")
    result.setdefault("message", "")
    result.setdefault("mismatches", [])
    result.setdefault("paper", None)
    result.setdefault("rank", None)
    return result


def _paper_id(paper):
    return paper.get("arxiv_id") or paper.get("id")


def _screen_paper(paper, question, criteria, source):
    text = paper.get("paper_text") or paper.get("abstract") or ""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Paper has no abstract/paper_text to screen.")
    decision = screen(text, question, criteria)
    paper["paper_text"] = text
    paper["screening"] = decision
    if decision.get("decision") != "include":
        return None
    paper["source"] = source
    return paper


def _verify_and_screen(entry, question, criteria, started):
    progress(f"Checking recommended citation {_entry_label(entry)!r} with arXiv...", started)
    check = _normalize_check(entry, _call_verifier(entry, question, criteria))
    paper = check.get("paper")
    if check.get("status") not in {"real", "verified", "valid", "found"} or not isinstance(paper, dict):
        return check, None

    paper["source"] = "user"
    progress(f"Citation is real ({_paper_id(paper)}); screening its abstract...", started)
    try:
        selected = _screen_paper(paper, question, criteria, "user")
    except Exception as error:
        check["status"] = "unchecked"
        check["message"] = f"The citation is real, but relevance screening failed ({error})."
        return check, None

    if selected is None:
        # A strong title-and-abstract match can correct a false negative from screening.
        grade = grade_papers(question, [paper], "paper_text").get(1)
        if grade and grade["grade"] >= 90:
            paper.update(grade)
            selected = paper

    if selected is None:
        check["status"] = "real_not_fit"
        reason = _safe_text(paper.get("screening", {}).get("reason"))
        check["message"] = "The paper is real, but it does not fit the question."
        if reason:
            check["message"] += " " + reason
        return check, None

    check["status"] = "real_fits"
    check["paper"] = selected
    check["message"] = "The paper is real and fits the research question."
    return check, selected


def _grade_papers(question, papers, warnings):
    try:
        grades = grade_papers(question, papers, "paper_text")
    except Exception as error:
        warnings.append(f"Relevance grading failed ({error}).")
        grades = {}
    for index, paper in enumerate(papers, start=1):
        result = grades.get(index)
        if result is None:
            paper["grade"] = None
            paper["reason"] = paper["screening"]["reason"]
            warnings.append(f"Using the screening reason for {_paper_id(paper)}; grading was unavailable.")
        else:
            paper.update(result)


def _rank_papers(papers):
    return sorted(papers, key=lambda paper: (
        -(paper["grade"] or 0), paper["source"] != "user", _paper_id(paper)
    ))


def run(question, user_entries=None):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Please enter a non-empty research question.")
    started = None
    original_question = question.strip()
    user_entries = user_entries or []
    warnings, citation_checks, fitting_papers = [], [], []

    # 1) Clarify the research question; use the clarified version downstream.
    progress("Step 1/8: clarifying the question (waiting for Ollama)...", started)
    try:
        clarification = clarify_question(original_question)
    except Exception as error:
        warnings.append(f"Clarification failed; using original question ({error}).")
        clarification = {
            "is_clear": False,
            "clarified_question": original_question,
            "note": "Original wording used because clarification failed.",
            "criteria": "Include papers directly addressing the research question; exclude papers sharing only keywords.",
        }
    clarified = clarification.get("clarified_question") or original_question
    criteria = clarification.get("criteria") or "Include papers directly addressing the research question."
    interrogative = r"^(how|what|which|why|when|where|who)\b"
    original_start = re.match(interrogative, original_question.lower())
    clarified_start = re.match(interrogative, clarified.lower())
    if original_start and clarified_start and original_start[1] != clarified_start[1]:
        clarified = original_question
        criteria = "Include papers that directly address the task in the research question."
        clarification = {
            "is_clear": True,
            "note": "",
        }
    progress(f"Clarification finished: {clarified}", started)
    # 2) Convert the clarified question into arXiv search queries.

    progress("Step 2/8: generating search keywords (waiting for Ollama)...", started)
    try:
        queries = build_queries(clarified)
    except Exception as error:
        queries = [fallback_query(clarified)]
        warnings.append(f"Keyword generation failed; fallback query used ({error}).")
    progress("Search queries ready: " + "; ".join(queries), started)

    # 3) Verify optional user-recommended citations.
    seen_ids = set()
    searched_ids = set()

    if not user_entries:
        progress(
            "Step 3/8: No recommended papers. Skipping verification.",
            started
        )
    else:
        progress(
            f"Step 3/8: verifying {len(user_entries)} recommended citation(s)...",
            started
        )

        for index, entry in enumerate(user_entries, start=1):
            progress(
                f"Recommended citation {index}/{len(user_entries)}",
                started
            )

            try:
                check, paper = _verify_and_screen(
                    entry, clarified, criteria, started
                )

            except Exception as error:
                check = {
                    "doi": _entry_label(entry),
                    "status": "unchecked",
                    "message": f"Citation check failed ({error}).",
                    "mismatches": [],
                    "paper": None,
                    "rank": None
                }
                paper = None

            citation_checks.append(check)

            verified = check.get("paper")

            identifier = _paper_id(verified) if isinstance(verified, dict) else None
            if paper is not None and identifier not in seen_ids:
                fitting_papers.append(paper)
            if identifier:
                seen_ids.add(identifier)

            progress(
                f"Citation status: {check.get('status', 'unknown')}",
                started
            )

    ungraded_citations = [paper for paper in fitting_papers if "grade" not in paper]
    if ungraded_citations:
        _grade_papers(clarified, ungraded_citations, warnings)

    # 4) Search arXiv for additional papers.
    progress("Step 4/8: searching arXiv...", started)

    current_queries = queries or [fallback_query(clarified)]
    tried = []
    page_offsets = {}
    accepted = Counter()
    rejection_reasons = []

    for round_index in range(MAX_SEARCH_ROUNDS):
        remaining_capacity = MAX_CANDIDATES_TOTAL - len(searched_ids)
        if len(fitting_papers) >= TOP_N or not current_queries or remaining_capacity <= 0:
            break

        round_limit = min(len(current_queries) * MAX_PER_QUERY, remaining_capacity)
        for query in current_queries:
            if query not in tried:
                tried.append(query)

        progress(
            f"Search round {round_index + 1}/{MAX_SEARCH_ROUNDS}",
            started
        )

        progress(f"Search queries: {current_queries}", started)
        progress("Starting arXiv API call...", started)

        try:
            found = find_papers(
                current_queries,
                exclude_ids=seen_ids | searched_ids,
                max_per_query=MAX_PER_QUERY,
                max_total=round_limit,
                page_offsets=page_offsets,
            )

            progress("arXiv API call completed.", started)

        except Exception as error:
            warnings.append(
                f"arXiv search failed ({error})."
            )
            progress(f"Search failed: {error}", started)
            found = []

        if not found:
            progress("No papers found in this round.", started)

        else:
            progress(
                f"Found {len(found)} candidate papers.",
                started
            )

            for index, paper in enumerate(found, start=1):

                identifier = _paper_id(paper)

                if not identifier:
                    continue

                if identifier in seen_ids or identifier in searched_ids:
                    continue

                searched_ids.add(identifier)

                progress(
                    f"Screening {index}/{len(found)}: "
                    f"{paper.get('title', identifier)}",
                    started
                )

                try:
                    selected = _screen_paper(
                        paper,
                        clarified,
                        criteria,
                        "search"
                    )

                except Exception as error:
                    warnings.append(
                        f"Screening failed for {identifier}: {error}"
                    )
                    continue

                if selected is not None:
                    _grade_papers(clarified, [selected], warnings)
                    grade = selected["grade"]
                    if grade is not None and grade < MIN_RELEVANCE:
                        rejection_reasons.append(selected["reason"])
                        progress(f"Excluded {identifier}: relevance grade {grade}/100.", started)
                        continue
                    fitting_papers.append(selected)
                    accepted[paper.get("search_query")] += 1

                    progress(
                        f"Included {identifier}. "
                        f"Total: {len(fitting_papers)}",
                        started
                    )

                else:
                    rejection_reasons.append(paper["screening"]["reason"])
                    progress(f"Excluded {identifier}.", started)

                if len(fitting_papers) >= TOP_N:
                    break

        if len(fitting_papers) >= TOP_N:
            break

        if round_index + 1 < MAX_SEARCH_ROUNDS and len(searched_ids) < MAX_CANDIDATES_TOTAL:
            progress("Planning follow-up queries and result pages.", started)
            feedback = list(dict.fromkeys(rejection_reasons))[-4:]
            current_queries = _follow_up_queries(
                original_question, tried, page_offsets, accepted, feedback, warnings
            )

    progress(
        f"Search completed. Found {len(fitting_papers)} relevant papers.",
        started
    )

    # 5) Rank screened papers; run slower enrichment only for the top five.
    if len(fitting_papers) < TOP_N:
        warnings.append(f"Found {len(fitting_papers)} relevant paper(s), fewer than {TOP_N}.")

    ranking = _rank_papers(fitting_papers)
    for rank_number, paper in enumerate(ranking, start=1):
        paper["rank"] = rank_number
    top_papers = ranking[:TOP_N]

    # 6) Extract key details and summarize each of the top five papers.

    for index, paper in enumerate(top_papers, start=1):
        identifier = _paper_id(paper) or f"paper {index}"
        progress(f"Extracting details {index}/{len(top_papers)}: {identifier} (waiting for Ollama)...", started)
        try:
            paper["details"] = extract(paper["paper_text"])
        except Exception as error:
            paper["details"] = None
            warnings.append(f"Details failed for {identifier} ({error}).")
        progress(f"Summarizing {index}/{len(top_papers)}: {identifier} (waiting for Ollama)...", started)
        try:
            paper["summary"] = summarize(paper["paper_text"])
        except Exception as error:
            paper["summary"] = ""
            warnings.append(f"Summary failed for {identifier} ({error}).")

    # 7) Explain the top five papers for the intended audience.
    for index, paper in enumerate(top_papers, start=1):
        identifier = _paper_id(paper) or f"paper {index}"
        progress(f"Explaining {index}/{len(top_papers)}: {identifier} (waiting for Ollama)...", started)
        try:
            result = explain(paper["paper_text"], AUDIENCE)
            paper["explanation"] = result.get("explanation", "")
            paper["quote"] = result.get("quote", "")
        except Exception as error:
            paper["explanation"] = paper["quote"] = ""
            warnings.append(f"Explanation failed for {identifier} ({error}).")

    ranks = {_paper_id(paper): paper.get("rank") for paper in ranking}
    for check in citation_checks:
        paper = check.get("paper")
        if isinstance(paper, dict):
            check["rank"] = ranks.get(_paper_id(paper))
            if check.get("status") == "real_fits" and check["rank"] is not None and check["rank"] > TOP_N:
                check["message"] = "The paper is real and relevant, but five other papers ranked higher."


    # 8) Return the complete report to main() for formatting and printing.
    progress("Pipeline complete; formatting report.", started)
    return {"original_question": original_question, "clarified_question": clarified,
            "is_clear": clarification.get("is_clear", False), "note": clarification.get("note", ""),
            "queries": queries, "citation_checks": citation_checks,
            "ranking": top_papers, "warnings": warnings}


def format_report(report):
    lines = ["LitScout", "", f"You asked: {report['original_question']}",
             f"Searching for: {report['clarified_question']}"]
    if not report.get("is_clear") and report.get("note"):
        lines.append(f"Clarification note: {report['note']}")
    lines.append("Search queries: " + "; ".join(report.get("queries", [])))

    if report.get("citation_checks"):
        lines.extend(["", "YOUR RECOMMENDED PAPERS"])
        for check in report["citation_checks"]:
            lines.append(f"{check.get('doi') or '(no DOI)'} — {str(check.get('status', 'unchecked')).upper()}")
            paper = check.get("paper")
            if isinstance(paper, dict):
                lines.append(f"  {paper.get('title', 'Untitled paper')}")
                lines.append(f"  {paper.get('link', '')}")
            if check.get("message"):
                lines.append("  " + str(check["message"]))
            for mismatch in check.get("mismatches", []):
                lines.append("  Note: " + str(mismatch))

    lines.extend(["", "TOP PAPERS FOR YOUR QUESTION"])
    papers = report.get("ranking", [])
    if not papers:
        lines.append("No relevant papers could be ranked.")
    for paper in papers:
        lines.extend(["", f"{paper.get('rank', '?')}. {paper.get('title', 'Untitled paper')}",
                      _safe_text(paper.get("link"))])
        if paper.get("reason"):
            lines.append("Why read it: " + str(paper["reason"]))
        details = paper.get("details")
        if isinstance(details, dict):
            lines.append("Key details:")
            for key in ("task", "data", "method", "results"):
                item = details.get(key)
                if isinstance(item, dict) and item.get("value"):
                    line = f"- {key.capitalize()}: {item['value']}"
                    if item.get("quote"):
                        line += f' Evidence: "{item["quote"]}"'
                    lines.append(line)
        if paper.get("summary"):
            lines.extend(["Summary:", str(paper["summary"])])
        if paper.get("quote"):
            lines.append(f'From the abstract: "{paper["quote"]}"')
        if paper.get("explanation"):
            lines.append("In plain English: " + str(paper["explanation"]))

    if report.get("warnings"):
        lines.extend(["", "Warnings:"])
        lines.extend("- " + warning for warning in report["warnings"])
    return "\n".join(lines)


def _read_user_papers():
    print("Optional: enter recommended arXiv DOI(s), one per line.")
    print("Type 'finish' when done; blank lines are ignored.")
    entries = []
    while True:
        entry = input("DOI (or 'finish'): ").strip()
        if entry.lower() == "finish":
            return entries
        if not entry:
            print("Blank input ignored. Enter a DOI or type 'finish' to finish.", flush=True)
            continue
        entries.append(entry)

def _run_and_print(question, entries=None):

    if entries is None:
        entries = []

    progress(f"Research question: {question}")

    if not entries:
        progress("No recommended papers. Searching automatically.")
    else:
        progress(f"Received {len(entries)} recommended papers.")

    report = run(question, entries)

    print("\n" + format_report(report), flush=True)


def _read_requests(filename):
    with open(filename, encoding="utf-8-sig") as stream:
        requests = json.load(stream)
    if isinstance(requests, dict):
        requests = [requests]
    if not isinstance(requests, list) or not requests:
        raise ValueError("Expected a request object or a non-empty list of requests.")
    for index, request in enumerate(requests, start=1):
        if not isinstance(request, dict) or not _safe_text(request.get("question")).strip():
            raise ValueError(f"Request {index} needs a non-empty question string.")
        papers = request.get("papers", [])
        if not isinstance(papers, list):
            raise ValueError(f"Request {index}: papers must be a list.")
        for paper in papers:
            if not isinstance(paper, (str, dict)):
                raise ValueError(f"Request {index}: expected a DOI string or citation object.")
    return requests


def main():
    parser = argparse.ArgumentParser(description="LitScout research paper finder")
    parser.add_argument("request_file", nargs="?", help="JSON file containing research requests")
    args = parser.parse_args()
    if args.request_file:
        try:
            requests = _read_requests(args.request_file)

        except (OSError, ValueError) as error:
            parser.error(f"{args.request_file}: {error}")

        for index, request in enumerate(requests, start=1):

            print(f"\n{'=' * 50}", flush=True)
            print(f"CASE {index}/{len(requests)}", flush=True)
            print(f"{'=' * 50}", flush=True)

            question = request["question"]
            entries = request.get("papers", [])

            try:
                _run_and_print(question, entries)

            except Exception as error:
                print(f"Case {index} failed: {error}", flush=True)
                continue

        print("\nAll test cases completed.", flush=True)
        return

    print("LitScout: research paper finder")
    print("Type a research question, or 'quit' to exit.")
    while True:
        try:
            question = input("\nQuestion: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break
        if question.lower() in {"quit", "exit"}:
            print("Goodbye.")
            break
        if not question:
            print("Please enter a non-empty research question.")
            continue
        try:
            entries = _read_user_papers()
            _run_and_print(question, entries)
        except (EOFError, KeyboardInterrupt):
            print("\nInput or run cancelled.")
        except Exception as error:
            print(f"Sorry, this question could not be completed: {error}")


if __name__ == "__main__":
    main()
