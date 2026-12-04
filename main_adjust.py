"""Interactive LitScout entry point.

Run from the project folder with: python main.py
Enter a research question, then optional recommended arXiv DOIs.
Type 'finish' to end the DOI list.

Pipeline: clarify -> make queries -> verify recommendations -> search/screen
-> rank candidates by abstract -> enrich only the top five with details, summary, and explanation.
Ranking intentionally happens before details and summaries to reduce LLM calls; grade_papers uses paper_text.
"""
from collections import Counter
import inspect
from time import perf_counter

from llm.arxiv_api import find_papers
from llm.clarifier import clarify_question
from llm.details import extract
from llm.explainer import explain
from llm.screener import screen
from llm.search import build_queries, fallback_query
from llm.summarizer import summarize
import llm.verifier as verifier_module

AUDIENCE = "a new student in a research lab"
TOP_N = 5
MAX_SEARCH_ROUNDS = 3
MAX_TOTAL_PER_ROUND = 12

def progress(message, started=None):
    """Print immediate progress messages around slow operations."""
    if started is None:
        print(f"[LitScout] {message}", flush=True)
    else:
        print(f"[LitScout +{perf_counter() - started:.1f}s] {message}", flush=True)


def broaden_queries(queries, round_number):
    """Broaden queries for either of the two optional search rounds."""
    if round_number == 1:
        result = []
        for query in queries:
            words = query.split()
            shorter = " ".join(words[:-1]) if len(words) > 2 else query
            if shorter and shorter not in result:
                result.append(shorter)
        return result or list(queries)

    words = [word for query in queries for word in query.split()]
    counts = Counter(words)
    order = {word: i for i, word in enumerate(dict.fromkeys(words))}
    common = sorted(counts, key=lambda word: (-counts[word], order[word]))[:2]
    return [" ".join(common)] if common else list(queries)


def _safe_text(value):
    return value if isinstance(value, str) else ""


def _entry_label(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("doi") or entry.get("title") or "(citation)"
    return "(invalid citation)"


def _call_verifier(entry, question, criteria):
    """Adapt to the verifier's current one- or three-argument function signature."""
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


def _rank_papers(question, papers, warnings, started):
    """Grade abstracts, then sort locally by the grade_papers output contract."""
    if not papers:
        return []
    progress(f"Ranking {len(papers)} screened paper(s) by abstract (waiting for Ollama)...", started)
    try:
        from llm.rank import grade_papers
        grades = grade_papers(question, papers, "paper_text")
        for index, paper in enumerate(papers, start=1):
            info = grades.get(index, grades.get(str(index), {}))
            if isinstance(info, dict):
                grade = info.get("grade", 0)
                paper["grade"] = grade if type(grade) is int and 0 <= grade <= 100 else 0
                paper["reason"] = _safe_text(info.get("reason"))
            else:
                paper["grade"] = 0
                paper["reason"] = ""
        return sorted(papers, key=lambda p: (-p.get("grade", 0), 0 if p.get("source") == "user" else 1))
    except Exception as error:
        warnings.append(f"Ranking failed; retaining screening order ({error}).")
        for paper in papers:
            paper.setdefault("grade", 0)
            paper.setdefault("reason", paper.get("screening", {}).get("reason", ""))
        return list(papers)


def run(question, user_entries=None):
    """Clarify, verify recommendations, search/screen, rank, then enrich top five."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Please enter a non-empty research question.")
    started = perf_counter()
    original_question = question.strip()
    user_entries = user_entries or []
    warnings, citation_checks, fitting_papers = [], [], []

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
    progress(f"Clarification finished: {clarified}", started)

    progress("Step 2/8: generating search keywords (waiting for Ollama)...", started)
    try:
        queries = build_queries(clarified)
    except Exception as error:
        queries = [fallback_query(clarified)]
        warnings.append(f"Keyword generation failed; fallback query used ({error}).")
    progress("Search queries ready: " + "; ".join(queries), started)

    seen_ids = set()
    progress(f"Step 3/8: verifying {len(user_entries)} recommended citation(s)...", started)
    for index, entry in enumerate(user_entries, start=1):
        progress(f"Recommended citation {index}/{len(user_entries)}", started)
        try:
            check, paper = _verify_and_screen(entry, clarified, criteria, started)
        except Exception as error:
            check = {"doi": _entry_label(entry), "status": "unchecked",
                     "message": f"The citation could not be checked ({error}).",
                     "mismatches": [], "paper": None, "rank": None}
            paper = None
        citation_checks.append(check)
        verified = check.get("paper")
        if isinstance(verified, dict) and _paper_id(verified):
            seen_ids.add(_paper_id(verified))
        if paper is not None:
            fitting_papers.append(paper)
        progress(f"Citation status: {check.get('status', 'unknown')}", started)

    progress("Step 4/8: searching arXiv and screening results...", started)
    current_queries = queries
    for round_index in range(MAX_SEARCH_ROUNDS):
        if len(fitting_papers) >= TOP_N:
            progress(f"Already have {len(fitting_papers)} fitting paper(s); stop searching.", started)
            break
        progress(f"arXiv search round {round_index + 1}/{MAX_SEARCH_ROUNDS} (may be rate-limited)...", started)
        try:
            found = find_papers(current_queries, exclude_ids=seen_ids,
                                max_per_query=10 if round_index == 0 else 20,
                                max_total=MAX_TOTAL_PER_ROUND)
        except Exception as error:
            warnings.append(f"arXiv search round {round_index + 1} failed ({error}).")
            found = []
        progress(f"Found {len(found)} candidate paper(s).", started)

        for index, paper in enumerate(found, start=1):
            identifier = _paper_id(paper)
            if not identifier or identifier in seen_ids:
                continue
            seen_ids.add(identifier)
            progress(f"Screening {index}/{len(found)}: {paper.get('title', identifier)} (waiting for Ollama)...", started)
            try:
                selected = _screen_paper(paper, clarified, criteria, "search")
            except Exception as error:
                warnings.append(f"Screening failed for {identifier}; skipped ({error}).")
                continue
            if selected:
                fitting_papers.append(selected)
                progress(f"Included {identifier}; total fitting: {len(fitting_papers)}.", started)
            else:
                progress(f"Excluded {identifier}.", started)

        if len(fitting_papers) >= TOP_N:
            break
        if round_index < MAX_SEARCH_ROUNDS - 1:
            current_queries = broaden_queries(queries, round_index + 1)
            progress("Fewer than five fit; broadening queries for the next round.", started)

    if len(fitting_papers) < TOP_N:
        warnings.append(f"Found {len(fitting_papers)} relevant paper(s), fewer than {TOP_N}.")

    # 5. Ranking uses paper_text, so it can run before costly enrichment.
    ranking = _rank_papers(clarified, fitting_papers, warnings, started)
    for rank_number, paper in enumerate(ranking, start=1):
        paper["rank"] = rank_number
    top_papers = ranking[:TOP_N]

    # 6. Details and summaries are needed only for the papers shown in the report.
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

    # 7. Explain the top five.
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

    # 8. Add final ranks to citation checks and return report data.
    ranks = {_paper_id(paper): paper.get("rank") for paper in ranking}
    for check in citation_checks:
        paper = check.get("paper")
        if isinstance(paper, dict):
            check["rank"] = ranks.get(_paper_id(paper))
            if check.get("status") == "real_fits" and check["rank"] is not None and check["rank"] > TOP_N:
                check["message"] = "The paper is real and relevant, but five other papers ranked higher."

    progress("Pipeline complete; formatting report.", started)
    return {"original_question": original_question, "clarified_question": clarified,
            "is_clear": clarification.get("is_clear", False), "note": clarification.get("note", ""),
            "queries": queries, "citation_checks": citation_checks,
            "ranking": top_papers, "warnings": warnings}


def format_report(report):
    """Format the user-facing report."""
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
    """Read optional arXiv DOI entries; blank lines are ignored, finish ends input."""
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


def main():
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
            progress(f"Received {len(entries)} recommended citation(s); starting pipeline.")
            report = run(question, entries)
            print("\n" + format_report(report), flush=True)
        except (EOFError, KeyboardInterrupt):
            print("\nInput or run cancelled.")
        except Exception as error:
            print(f"Sorry, this question could not be completed: {error}")


if __name__ == "__main__":
    main()
