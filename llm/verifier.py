"""Verifier: checks with arXiv that each paper the researcher supplied is real. (README, Goals, number 6.)

Function: check_citation(entry)

Input (one item of "papers" in the README's request):
    An arXiv DOI (str), or a dict with some of doi, title and abstract, which may be wrong.
    Sample: "10.48550/arXiv.1706.03762"
            {"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}

Output (dict): the CitationCheck described in PLAN.md:
    doi (str or None): the DOI the researcher gave, or arXiv's DOI if we found the paper by its title.
    status (str): real       the paper is on arXiv
                  broken     no such paper exists on arXiv
                  unchecked  arXiv could not be reached, so we don't know
    message (str): one or two sentences to show the researcher.
    mismatches (list of str): what the researcher got wrong about a real paper. Often empty.
    paper (dict or None): arXiv's own arxiv_id, title, abstract, link and paper_text, plus
                          source = "user". None unless the status is real.
    rank (None): filled in later, by the ranking step.

The rules:
    1. If a DOI is given, the DOI decides. A wrong title on a real DOI is only a mismatch.
    2. If there is no DOI, the title must be the same, word for word, as a title on arXiv.
    Capital letters, accents, punctuation and spaces don't count when comparing.

This file does not decide if a paper fits the question. That step will change "real" into
PLAN.md's "real_fits" or "real_not_fit". No LLM is used, so nothing can be made up.
It never raises an error for a bad paper or a lost connection.

Test it: python3 llm/verifier.py      (checks the papers in data/verifier_test.json)
"""
import json
import re
import sys

if __package__:
    from .arxiv_api import fetch_paper, parse_arxiv_id, search_by_title, simplify
    from .utils import load_data
else:
    from arxiv_api import fetch_paper, parse_arxiv_id, search_by_title, simplify
    from utils import load_data


def same_key(text):
    """Text to compare with: only small letters and digits, so "A4" equals arXiv's "$A_4$"."""
    return simplify(text).replace(" ", "")


def check_citation(entry):
    if not isinstance(entry, dict):
        entry = {"doi": entry}
    # str(... or "") turns a missing value into "".
    doi = str(entry.get("doi") or "").strip()
    title = same_key(str(entry.get("title") or ""))
    abstract = same_key(str(entry.get("abstract") or ""))

    check = {"doi": doi or None, "status": "broken", "message": "", "mismatches": [],
             "paper": None, "rank": None}
    paper = None

    # 1. Ask arXiv for the paper, by its DOI if there is one, or else by its title.
    try:
        if doi:
            # parse_arxiv_id does not know "doi:" at the start, so remove it.
            arxiv_id = parse_arxiv_id(re.sub(r"^doi:\s*", "", doi, flags=re.IGNORECASE))
            if arxiv_id:
                paper = fetch_paper(arxiv_id)
                check["message"] = "The DOI is broken: no paper exists."
            else:
                check["message"] = "This is not an arXiv DOI, so no paper exists on arXiv."
        elif title:
            check["message"] = "No DOI was given, and no arXiv paper has this exact title."
            for found in search_by_title(entry["title"], max_results=25):
                if same_key(found["title"]) == title:
                    paper = found
                    check["doi"] = "10.48550/arXiv." + found["arxiv_id"]
                    break
        else:
            check["message"] = "There is no DOI or title to check."
    except Exception as error:
        # Never call a paper broken only because the connection or arXiv failed.
        check["status"] = "unchecked"
        check["message"] = "The paper could not be checked. " + str(error)

    # 2. If arXiv has it, use arXiv's data and list what the researcher got wrong.
    if paper:
        if title and title != same_key(paper["title"]):
            check["mismatches"].append("The title is different from the one on arXiv.")
        # Part of the real abstract is fine, so we only ask if it is inside arXiv's abstract.
        if abstract not in same_key(paper["abstract"]):
            check["mismatches"].append("The abstract is different from the one on arXiv.")
        check["status"] = "real"
        check["message"] = " ".join(["The paper is real."] + check["mismatches"])
        check["paper"] = {**paper, "source": "user"}

    return check


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")   # so Windows can print letters such as "ö"
    for request in load_data("verifier_test.json"):
        for entry in request["papers"]:
            print(json.dumps(check_citation(entry), indent=2, ensure_ascii=False))
