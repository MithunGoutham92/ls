"""arXiv API: finds papers on arXiv. No LLM is used in this file.

Functions:
    parse_arxiv_id(reference)             gets the arXiv ID out of a DOI
    fetch_paper(arxiv_id)                 asks arXiv for one paper by its ID
    search_arxiv(query, max_results)      sends one search query to arXiv (keywords)
    search_by_title(title, max_results)   finds papers by their title
    find_papers(queries, exclude_ids)     runs many queries and joins the results

A paper is a dict:
    arxiv_id (str):   the arXiv ID without a version, such as "1706.03762".
    title (str):      the title from arXiv.
    abstract (str):   the abstract from arXiv.
    link (str):       "https://arxiv.org/abs/" + arxiv_id.
    paper_text (str): the abstract, one numbered sentence per line ([S1], [S2], ...).
    source (str):     only set by find_papers, to "search".

fetch_paper, search_arxiv and search_by_title raise ConnectionError if arXiv can't be reached.
Test it: python3 llm/arxiv_api.py
"""
import difflib
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# This lets the file work both as "python3 llm/arxiv_api.py" and as "from llm.arxiv_api import ...".
if __package__:
    from .utils import split_sentences
else:
    from utils import split_sentences

API_URL = "https://export.arxiv.org/api/query"

# arXiv's reply is XML. Every tag name in it starts with this text (its "namespace"),
# so <title> must be asked for as ATOM + "title".
ATOM = "{http://www.w3.org/2005/Atom}"

# arXiv's rule: no more than one request every 3 seconds.
WAIT_SECONDS = 3
TRIES = 3
last_request_time = 0.0

# What may come before the ID: a DOI, an arXiv web address, or "arXiv:".
PREFIX = (r"(?:https?://)?(?:dx\.)?(?:doi\.org/)?10\.48550/arxiv\."
          r"|(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/"
          r"|arxiv:")
# The two ways arXiv writes an ID: "1706.03762" (since 2007) and "hep-th/9901001" (before).
ID = r"\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7}"
# An optional prefix, the ID, and an optional version such as "v2".
REFERENCE = re.compile(rf"(?:{PREFIX})?({ID})(?:v\d+)?", re.IGNORECASE)


def parse_arxiv_id(reference):
    """Gets the arXiv ID out of a DOI. It does not contact arXiv.

    Input:
        reference (str): a DOI such as "10.48550/arXiv.1706.03762". A web address such as
            "https://arxiv.org/abs/1706.03762v7" or an ID on its own also works.

    Output:
        The arXiv ID without its version, such as "1706.03762".
        None if the text is not an arXiv DOI, address or ID.
    """
    if not isinstance(reference, str):
        return None
    match = REFERENCE.fullmatch(reference.strip())
    if not match:
        return None
    return match.group(1)


def ask_arxiv(params):
    """Sends one request to arXiv and returns the list of <entry> elements in its reply.

    Each <entry> is one paper. The list is empty if arXiv found nothing.
    Raises ConnectionError if arXiv can't be reached after 3 tries.
    """
    global last_request_time
    url = API_URL + "?" + urllib.parse.urlencode(params)
    problem = None

    for attempt in range(TRIES):
        # Wait until 3 seconds have passed since the last request.
        wait = WAIT_SECONDS - (time.time() - last_request_time)
        if wait > 0:
            time.sleep(wait)
        last_request_time = time.time()

        try:
            with urllib.request.urlopen(url, timeout=30) as reply:
                xml_text = reply.read().decode("utf-8")
            return ET.fromstring(xml_text).findall(ATOM + "entry")
        except urllib.error.HTTPError as error:
            # 400 means arXiv says the ID is not written correctly: there is no such paper.
            if error.code == 400:
                return []
            problem = error  # arXiv's server had a problem, so try again
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as error:
            problem = error  # network problem or broken reply, so try again

    raise ConnectionError("arXiv could not be reached: " + str(problem))


def number_sentences(abstract):
    """Turns an abstract into paper_text: one sentence per line, numbered [S1], [S2], ..."""
    lines = []
    for number, sentence in enumerate(split_sentences(abstract), start=1):
        lines.append("[S" + str(number) + "] " + sentence)
    return "\n".join(lines)


def entry_to_paper(entry):
    """Turns one <entry> of arXiv's reply into a paper dict.

    Returns None if the entry is not a paper (arXiv reports some errors as an entry).
    """
    entry_id = entry.findtext(ATOM + "id", "")
    # " ".join(text.split()) removes line breaks and repeated spaces.
    title = " ".join(entry.findtext(ATOM + "title", "").split())
    abstract = " ".join(entry.findtext(ATOM + "summary", "").split())

    # A real paper's id looks like "http://arxiv.org/abs/1706.03762v7".
    if "/abs/" not in entry_id or not title or not abstract:
        return None

    # Keep the part after "/abs/" and remove the version ("v7") from its end.
    arxiv_id = re.sub(r"v\d+$", "", entry_id.split("/abs/")[1])

    return {
        "arxiv_id": arxiv_id,
        "title": title,
        "abstract": abstract,
        "link": "https://arxiv.org/abs/" + arxiv_id,
        "paper_text": number_sentences(abstract),
    }


def fetch_paper(arxiv_id):
    """Asks arXiv for one paper by its ID. This is how we check that a paper exists.

    Input:
        arxiv_id (str): an ID from parse_arxiv_id, such as "1706.03762".

    Output:
        A paper dict, or None if arXiv has no paper with this ID.

    Raises ConnectionError if arXiv can't be reached.
    """
    entries = ask_arxiv({"id_list": arxiv_id})
    if not entries:
        return None
    return entry_to_paper(entries[0])


def search_arxiv(query, max_results=10):
    """Sends one search query to arXiv.

    Input:
        query (str): a few keywords, such as "snow vehicle detection".
        max_results (int): the most papers to return.

    Output:
        A list of paper dicts, best match first. An empty list if nothing matches.

    Raises ConnectionError if arXiv can't be reached.
    """
    # "snow vehicle detection" becomes "all:snow AND all:vehicle AND all:detection".
    # "all:" tells arXiv to look for the word anywhere in the paper's record.
    words = re.findall(r"[A-Za-z0-9]+", query)
    if not words:
        return []
    search_query = " AND ".join("all:" + word for word in words)

    entries = ask_arxiv({
        "search_query": search_query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
    })

    papers = []
    for entry in entries:
        paper = entry_to_paper(entry)
        if paper:
            papers.append(paper)
    return papers


def simplify(text):
    """Makes text easy to compare: small letters and digits only, with single spaces.

    "Modular $A_4$ Symmetry" and "modular A₄ symmetry" both become "modular a 4 symmetry".
    """
    text = unicodedata.normalize("NFKD", text)  # "ö" becomes "o" + accent, "₄" becomes "4"
    text = "".join(c for c in text if not unicodedata.combining(c))  # drop the accents
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def title_match(title_a, title_b):
    """Says how alike two titles are, from 0 (nothing in common) to 1 (the same)."""
    return difflib.SequenceMatcher(None, simplify(title_a), simplify(title_b)).ratio()


def search_by_title(title, max_results=5):
    """Finds papers by their title.

    Input:
        title (str): a paper's title, or most of it. Small differences are fine:
            capital letters, punctuation, and maths typed as "A4" in place of "$A_4$".
        max_results (int): the most papers to return.

    Output:
        A list of paper dicts, closest title first. An empty list if nothing matches.
        Use title_match(title, paper["title"]) to see how close each one is.

    Raises ConnectionError if arXiv can't be reached.
    """
    # "ti:" tells arXiv to look in titles only. Words under 3 letters ("is", "a", "4")
    # are left out, because arXiv finds nothing when they are in the search.
    words = [word for word in simplify(title).split() if len(word) >= 3]
    if not words:
        return []
    search_query = " AND ".join("ti:" + word for word in words)

    entries = ask_arxiv({
        "search_query": search_query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
    })

    papers = []
    for entry in entries:
        paper = entry_to_paper(entry)
        if paper:
            papers.append(paper)

    # Put the paper whose title is closest to the one asked for first.
    papers.sort(key=lambda paper: title_match(title, paper["title"]), reverse=True)
    return papers


def find_papers(queries, exclude_ids, max_per_query=10, max_total=30):
    """Runs every search query and joins the results into one list.

    Input:
        queries (list of str): search queries, such as the output of build_queries.
        exclude_ids (set of str): arXiv IDs we already have. These papers are left out.
        max_per_query (int): the most results to take from each query.
        max_total (int): the most papers to return altogether.

    Output:
        A list of paper dicts with "source" set to "search". No paper appears twice.

    Raises ConnectionError only if arXiv could not be reached for any of the queries.
    """
    results = []  # one list of papers for each query that worked
    problem = None

    for query in queries:
        try:
            results.append(search_arxiv(query, max_per_query))
        except ConnectionError as error:
            problem = error  # skip this query and go on with the others

    if queries and not results:
        raise ConnectionError(str(problem))

    # Take the first result of every query, then the second of every query, and so on.
    # This way each query's best matches get in before the list is full.
    papers = []
    seen = set(exclude_ids)
    for position in range(max_per_query):
        for result in results:
            if position >= len(result) or len(papers) >= max_total:
                continue
            paper = result[position]
            if paper["arxiv_id"] in seen:
                continue
            seen.add(paper["arxiv_id"])
            paper["source"] = "search"
            papers.append(paper)

    return papers


if __name__ == "__main__":
    print("1: look up a DOI or arXiv ID   2: search by title   3: search by keywords")
    choice = input("Choose 1, 2 or 3: ").strip()
    if choice == "1":
        reference = input("DOI or arXiv ID: ")
        arxiv_id = parse_arxiv_id(reference)
        if arxiv_id is None:
            print("This is not an arXiv DOI.")
        else:
            print(fetch_paper(arxiv_id) or "No paper exists with the ID " + arxiv_id + ".")
    elif choice == "2":
        title = input("Title: ")
        for paper in search_by_title(title):
            match = round(title_match(title, paper["title"]), 2)
            print(paper["arxiv_id"], match, paper["title"])
    else:
        query = input("Keywords: ")
        for paper in find_papers([query], set(), max_per_query=5):
            print(paper["arxiv_id"], paper["title"])
