"""arXiv API: finds papers on arXiv. This file does not use the AI model.

arXiv (arxiv.org) is a website where researchers post their papers. Its API lets a
program ask for papers by requesting a web address; arXiv sends back the papers as text.
No account or password is needed.

Two words used below:
    arXiv ID: the number arXiv gives each paper, such as "1706.03762".
    DOI:      a permanent ID for a published work. An arXiv paper's DOI is
              "10.48550/arXiv." followed by its arXiv ID.

Why this file is needed:
    LitScout must only ever show real papers. So every title, abstract and link in the
    program comes from arXiv through this file, never from the AI model's memory and
    never from what the researcher typed. The file has two jobs:
      1. Check a paper the researcher was recommended: does it exist, and what are its
         real title and abstract?
      2. Find more papers on the researcher's question.

Functions the rest of the program uses:
    parse_arxiv_id(reference)             gets the arXiv ID out of a DOI          
    fetch_paper(arxiv_id)                 asks arXiv for one paper by its ID       
    title_match(title_a, title_b)         says how alike two titles are            
    search_by_title(title, max_results)   finds papers by their title              
    search_arxiv(query, max_results)      finds papers by keywords                 
    find_papers(queries, exclude_ids)     runs many searches and joins the results 

Helper functions used only inside this file:
    ask_arxiv(params)                     sends a request to arXiv and reads the reply
    explain_problem(problem)              says in plain words why a request failed
    entry_to_paper(entry)                 turns one paper in the reply into a paper dict
    run_search(search_query, max_results) sends a finished search and returns the papers
    number_sentences(abstract)            numbers the sentences of an abstract
    simplify(text)                        makes text easy to compare
    title_search(words, max_results)      asks arXiv for titles that contain every word

A paper is a dict:
    arxiv_id (str):   the arXiv ID, such as "1706.03762".
    title (str):      the title from arXiv.
    abstract (str):   the abstract from arXiv.
    link (str):       "https://arxiv.org/abs/" + arxiv_id.
    paper_text (str): the abstract, one numbered sentence per line ([S1], [S2], ...).
    source (str):     only set by find_papers, to "search".

Each function says below what it raises when arXiv can't be reached or refuses a request.

How this file follows arXiv's rules (https://info.arxiv.org/help/api/user-manual.html):
    - At most one request every 3 seconds, one at a time (see ask_arxiv).
    - At most 2000 papers per request (see MAX_PER_REQUEST).
    - The same question is never sent twice while the program runs: the first answer
      is kept and reused (see saved_answers).
    - Papers are looked up with "id_list", as arXiv asks.
Test it: python3 llm/arxiv_api.py
"""
import difflib
import re
import socket
import ssl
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

# The web address that every request goes to.
API_URL = "https://export.arxiv.org/api/query"

# arXiv replies in XML: text where each piece of data sits between two tags,
# such as <title>Attention Is All You Need</title>.
# In arXiv's reply, the real name of every tag starts with the text below,
# so to read <title> we must ask for ATOM + "title".
ATOM = "{http://www.w3.org/2005/Atom}"

# arXiv's rule: no more than one request every 3 seconds.
WAIT_SECONDS = 3
# How many times to try a request before giving up.
TRIES = 2
# How long to wait before trying again when arXiv says it is busy and does not say
# how long to wait.
BUSY_WAIT_SECONDS = 15
# The longest we will wait before trying again. If arXiv asks for a longer wait,
# we stop at once instead of keeping the program waiting.
MAX_BUSY_WAIT_SECONDS = 20
# When the last request was sent, so we know how long to wait before the next one.
last_request_time = 0.0
# arXiv's rule: at most 2000 papers in one request.
MAX_PER_REQUEST = 30
# Answers arXiv has already given, so we never ask the same question twice.
# arXiv only adds new papers once a day, so an answer stays correct while the program runs.
# Each key is the web address we requested; each value is the list of papers in the reply.
REQUEST_TIMEOUT = 15
saved_answers = {}

# The three lines below are patterns. A pattern describes what a piece of text must
# look like, and Python's "re" module checks whether a text fits it.
# In a pattern, \d means "a digit", {4} means "4 of them", ? means "may be missing",
# and | means "or".

# What may come before the ID: a DOI, an arXiv web address, or "arXiv:".
PREFIX = (r"(?:https?://)?(?:dx\.)?(?:doi\.org/)?10\.48550/arxiv\."
          r"|(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/"
          r"|arxiv:")
# The two ways arXiv writes an ID: "1706.03762" (since 2007) and "hep-th/9901001" (before).
ID = r"\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7}"
# The whole text: the part before the ID (may be missing), the ID, and a version such
# as "v2" (may be missing). arXiv adds v1, v2, ... each time the authors update a paper.
# Capital and small letters count as the same.
REFERENCE = re.compile(rf"(?:{PREFIX})?({ID})(?:v\d+)?", re.IGNORECASE)


def parse_arxiv_id(reference):
    """Gets the arXiv ID out of a DOI, an arXiv web address, or an ID on its own.

    "10.48550/arXiv.1706.03762" and "https://arxiv.org/abs/1706.03762v7" both give
    "1706.03762". arXiv can only look a paper up by this ID, not by its DOI.

    It only checks the text against the pattern REFERENCE and does not contact arXiv,
    so it cannot tell whether the paper exists. fetch_paper does that.

    Input:
        reference (str): a DOI, an arXiv web address, or an arXiv ID.

    Output:
        The arXiv ID without its version, such as "1706.03762".
        None if the text holds no arXiv ID, which means the DOI is not an arXiv paper's.
    """
    if not isinstance(reference, str):
        return None
    match = REFERENCE.fullmatch(reference.strip())
    if not match:
        return None
    return match.group(1)


def explain_problem(problem):
    """Says in plain words why a request to arXiv failed, and what to do about it.

    "arXiv could not be reached" can mean no internet, a setup step missing on this
    computer, or arXiv being busy, and each has a different fix. problem is the error
    the last try ended with. Returns one or two sentences (str), followed by Python's
    own error text in brackets.
    """
    # For a connection error, the real cause is stored inside it as "reason".
    reason = getattr(problem, "reason", problem)
    details = " (Technical details: " + str(problem) + ")"

    # arXiv answered, but with an error number.
    if isinstance(problem, urllib.error.HTTPError):
        if problem.code == 429:
            cause = ("Cause: arXiv is getting too many requests from this computer or network "
                     "and asked us to slow down. Wait a few minutes and try again.")
        elif problem.code >= 500:
            cause = ("Cause: arXiv's own server has a problem right now (error "
                     + str(problem.code) + "). Try again in a few minutes.")
        else:
            cause = "Cause: arXiv refused the request (error " + str(problem.code) + ")."

    # This computer could not check that it is really talking to arXiv.
    elif isinstance(reason, ssl.SSLCertVerificationError):
        cause = ("Cause: Python on this computer cannot make secure connections yet. "
                 "On a Mac, run \"Install Certificates.command\" in the Applications/Python 3.x "
                 "folder once. See \"Mac setup for arXiv\" in PLAN.md.")

    # arXiv took too long to answer.
    elif isinstance(reason, TimeoutError):
        cause = ("Cause: arXiv did not answer within 30 seconds. The internet connection "
                 "may be slow, or arXiv may be busy. Try again.")

    # The name "export.arxiv.org" could not be looked up, which nearly always means
    # this computer is not connected to the internet.
    elif isinstance(reason, socket.gaierror):
        cause = ("Cause: this computer does not seem to be connected to the internet. "
                 "Check the Wi-Fi or network cable and try again.")

    # The reply arrived but was not the XML we expect.
    elif isinstance(problem, ET.ParseError):
        cause = ("Cause: arXiv sent a reply that could not be read. This is usually a "
                 "short-lived problem on arXiv's side. Try again.")

    # Any other failure to connect.
    else:
        cause = ("Cause: the connection to arXiv failed. Check the internet connection "
                 "and try again.")

    return cause + details


def ask_arxiv(params):
    global last_request_time

    url = API_URL + "?" + urllib.parse.urlencode(params)

    if url in saved_answers:
        print("[arXiv] Using cached results.", flush=True)
        return saved_answers[url]

    problem = None

    for attempt in range(TRIES):

        wait = WAIT_SECONDS - (time.time() - last_request_time)

        if wait > 0:
            time.sleep(wait)

        last_request_time = time.time()

        print(
            f"[arXiv] Attempt {attempt + 1}/{TRIES}",
            flush=True
        )

        print(f"[arXiv] Request: {url}", flush=True)

        try:
            with urllib.request.urlopen(
                url, timeout=REQUEST_TIMEOUT
            ) as reply:
                xml_text = reply.read().decode("utf-8")

            entries = ET.fromstring(xml_text).findall(
                ATOM + "entry"
            )

            if entries and "/api/errors" in entries[0].findtext(
                ATOM + "id", ""
            ):
                raise ValueError(
                    "arXiv refused the request: "
                    + entries[0].findtext(
                        ATOM + "summary", "no reason given"
                    )
                )

            saved_answers[url] = entries

            print(
                f"[arXiv] Received {len(entries)} entries.",
                flush=True
            )

            return entries

        except urllib.error.HTTPError as error:

            problem = error

            print(
                f"[arXiv] HTTP error: {error.code}",
                flush=True
            )

            if error.code == 400:
                raise ValueError(
                    "arXiv refused the request."
                ) from None

            if error.code in (429, 503):

                if attempt == TRIES - 1:
                    break

                retry_after = error.headers.get(
                    "Retry-After", ""
                )

                if retry_after.isdigit():
                    busy_wait = int(retry_after)
                elif retry_after:
                    # Do not retry early if the server supplies
                    # a Retry-After format we cannot interpret.
                    break
                else:
                    busy_wait = BUSY_WAIT_SECONDS

                if busy_wait > MAX_BUSY_WAIT_SECONDS:
                    print(
                        "[arXiv] Server requested a long wait. "
                        "Stopping this request.",
                        flush=True
                    )
                    break

                print(
                    f"[arXiv] Server busy. Waiting {busy_wait}s.",
                    flush=True
                )

                time.sleep(busy_wait)

        except (
            urllib.error.URLError,
            TimeoutError,
            ET.ParseError
        ) as error:

            problem = error

            print(
                f"[arXiv] Request failed: {error}",
                flush=True
            )

    raise ConnectionError(
        "arXiv could not be reached. "
        + explain_problem(problem)
    )


def number_sentences(abstract):
    """Puts [S1], [S2], ... in front of each sentence of an abstract, one per line.

    "Cameras fail in fog. We test a new sensor." becomes
        [S1] Cameras fail in fog.
        [S2] We test a new sensor.
    The AI model names the sentence that backs up each claim, such as "S2", so our code
    can check that the sentence exists. The result (str) is called paper_text.
    """
    lines = []
    for number, sentence in enumerate(split_sentences(abstract), start=1):
        lines.append("[S" + str(number) + "] " + sentence)
    return "\n".join(lines)


def entry_to_paper(entry):
    """Turns one paper in arXiv's reply (an item from ask_arxiv) into a paper dict.

    This way the rest of the program never has to read arXiv's XML. Returns the paper
    dict described at the top of this file, or None if the entry is not a paper (arXiv
    can send an error message where a paper should be).
    """
    entry_id = entry.findtext(ATOM + "id", "")
    # Long titles and abstracts arrive with line breaks in them.
    # " ".join(text.split()) puts the text on one line with single spaces.
    title = " ".join(entry.findtext(ATOM + "title", "").split())
    abstract = " ".join(entry.findtext(ATOM + "summary", "").split())

    # A real paper's id looks like "http://arxiv.org/abs/1706.03762v7".
    if "/abs/" not in entry_id or not title or not abstract:
        return None

    # Keep the part after "/abs/" and remove the version ("v7") from its end,
    # so that the same paper always has the same ID.
    arxiv_id = re.sub(r"v\d+$", "", entry_id.split("/abs/")[1])

    return {
        "arxiv_id": arxiv_id,
        "title": title,
        "abstract": abstract,
        "link": "https://arxiv.org/abs/" + arxiv_id,
        "paper_text": number_sentences(abstract),
    }


def fetch_paper(arxiv_id):
    """Asks arXiv for one paper by its ID, and returns its real title, abstract and link.

    This is how we check that a recommended paper exists. If it does, use arXiv's title
    and abstract, not what the researcher typed, which may be wrong.

    Input:
        arxiv_id (str): an ID from parse_arxiv_id, such as "1706.03762".

    Output:
        A paper dict, or None if arXiv has no paper with this ID.

    Stops with a ConnectionError if arXiv can't be reached. This is different from
    "the paper does not exist": the caller must not call the DOI broken in that case.
    """
    # "id_list" asks arXiv for the paper with this ID.
    try:
        entries = ask_arxiv({"id_list": arxiv_id})
    except ValueError:
        # arXiv refused the ID as badly written, so no paper has this ID.
        return None
    if not entries:
        return None
    return entry_to_paper(entries[0])


def run_search(search_query, max_results, start=0):
    """Sends a finished search to arXiv and returns the papers it finds, best match first.

    This is a helper for search_arxiv and title_search, which only differ in the
    search they build. search_query is in arXiv's own form, such as
    "all:snow AND all:vehicle". It returns a list of paper dicts.
    """
    entries = ask_arxiv({
        "search_query": search_query,
        "start": start,
        "max_results": min(max_results, MAX_PER_REQUEST),
        "sortBy": "relevance",        # best match first
    })

    papers = []
    for entry in entries:
        paper = entry_to_paper(entry)
        if paper:
            papers.append(paper)
    return papers


# Very common words. arXiv's search does not handle them well: a title search that
# asks for one of them finds nothing at all, and a keyword search finds far fewer
# papers ("attention" finds over 100,000, "attention the" finds 55). So we leave them
# out of every search.
COMMON_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "if", "in",
    "into", "is", "it", "its", "no", "not", "of", "on", "or", "such", "than", "that",
    "the", "their", "then", "there", "these", "they", "this", "to", "was", "were",
    "will", "with",
}


def search_arxiv(query, max_results=10, start=0):
    """Searches arXiv for papers that contain all of the given keywords.

    This is how the program finds papers of its own, when the recommended ones don't
    answer the question or there are none. The words may be anywhere in a paper's
    title, abstract or author list. Very common words ("the", "of", ...; see
    COMMON_WORDS) are left out. The word OR, in capitals, splits the query into
    separate sets of keywords, and a paper only needs to match one set. The whole
    query is one request to arXiv.

    Input:
        query (str): a few keywords, such as "snow vehicle detection", or several sets
            of them joined by OR, such as "snow vehicle OR rain car".
        max_results (int): the most papers to return. arXiv allows at most 2000 in one
            request, so a larger number is lowered to 2000.

    Output:
        A list of paper dicts, best match first. An empty list if nothing matches.

    Stops with a ConnectionError if arXiv can't be reached.
    Stops with a ValueError if arXiv refused the search. The message gives arXiv's reason.
    """
    # Cut the query wherever OR stands as a whole word in capitals. \b means "the edge
    # of a word", so the "or" inside "ORCA" or "world" does not count.
    groups = []
    for part in re.split(r"\bOR\b", query):
        words = [word for word in simplify(part).split() if word not in COMMON_WORDS]
        # Skip empty parts, such as the one left by "OR" at the very start, or a part
        # made only of common words.
        if words:
            # "snow vehicle" becomes "all:snow AND all:vehicle".
            # "all:" tells arXiv to look for the word anywhere: title, abstract, authors.
            # "AND" means the paper must have every word.
            groups.append(" AND ".join("all:" + word for word in words))
    if not groups:
        return []

    if len(groups) == 1:
        search_query = groups[0]
    else:
        # "snow vehicle OR rain car" becomes
        # "(all:snow AND all:vehicle) OR (all:rain AND all:car)".
        # The brackets keep each part's words together, and "OR" means a paper only
        # needs to match one part.
        search_query = " OR ".join("(" + group + ")" for group in groups)

    return run_search(search_query, max_results, start=start)


def simplify(text):
    """Makes text easy to compare: small letters and digits only, with single spaces.

    "Modular $A_4$ Symmetry" and "modular A₄ symmetry" both become "modular a 4
    symmetry". This matters because arXiv writes maths in LaTeX ("$A_4$"), while a
    researcher will probably type "A4". Use the result only for comparing, never for
    showing.
    """
    # Split special characters into plain ones: "ö" becomes "o" followed by a separate
    # accent mark, and "₄" becomes "4". ("NFKD" is the name of this way of splitting.)
    text = unicodedata.normalize("NFKD", text)
    # Drop the accent marks.
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Make the letters small, and turn everything that is not a letter or digit into a space.
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def title_match(title_a, title_b):
    """Says how alike two titles are, from 0 (nothing in common) to 1 (the same).

    0.9 or more means they are almost certainly the same title. Capital letters,
    punctuation and accents are ignored (see simplify). Used to spot a recommended
    paper whose given title differs from arXiv's, and to pick the right paper out of
    a title search.
    """
    return difflib.SequenceMatcher(None, simplify(title_a), simplify(title_b)).ratio()


def title_search(words, max_results):
    """Asks arXiv for papers whose title contains every one of the given words.

    This is a helper for search_by_title. It returns a list of paper dicts.
    """
    # "ti:" tells arXiv to look in titles only. "AND" means the title must have every word.
    search_query = " AND ".join("ti:" + word for word in words)
    return run_search(search_query, max_results, start=start)


def search_by_title(title, max_results=5):
    """Finds papers by their title, closest title first.

    For when we have a title but no working DOI. It asks arXiv for papers whose title
    has every word of the given title, leaving out common words and words under 3
    letters, because arXiv finds nothing when those are in a title search. If that
    finds nothing (for example, a word was misspelled), it tries again with only the
    three longest words. Then it sorts the results with title_match.

    Input:
        title (str): a paper's title, or most of it. Small differences are fine:
            capital letters, punctuation, and maths typed as "A4" in place of "$A_4$".
        max_results (int): the most papers to return.

    Output:
        A list of paper dicts, closest title first. An empty list if nothing matches.
        The first paper is only the closest one arXiv has. Check it with
        title_match(title, paper["title"]) before treating it as the paper you wanted.

    Stops with a ConnectionError if arXiv can't be reached.
    Stops with a ValueError if arXiv refused the search. The message gives arXiv's reason.
    """
    words = []
    for word in simplify(title).split():
        if len(word) >= 3 and word not in COMMON_WORDS and word not in words:
            words.append(word)
    if not words:
        return []

    # Ask for more papers than we need. Several papers can share most of their title
    # words, and the one we want is not always the first that arXiv returns.
    papers = title_search(words, max_results * 4)

    if not papers and len(words) > 3:
        # Nothing has every word. Try again with only the three longest words.
        longest = sorted(words, key=len, reverse=True)[:3]
        papers = title_search(longest, max_results * 4)

    # Put the paper whose title is closest to the one asked for first.
    # "key" gives the number to sort by; "reverse=True" puts the highest number first.
    papers.sort(key=lambda paper: title_match(title, paper["title"]), reverse=True)
    return papers[:max_results]


def find_papers(
    queries,
    exclude_ids,
    max_per_query=5,
    max_total=5,
    *,
    page_offsets=None,
):
    """Find unique papers and optionally track the next page for each query.

    A short page marks a query as exhausted with a None offset. A failed
    request leaves its offset unchanged so a later request can retry it.
    """
    results = []
    problem = None
    consecutive_failures = 0

    for index, query in enumerate(queries, start=1):

        print(
            f"[arXiv] Query {index}/{len(queries)}: {query}",
            flush=True
        )

        try:
            if page_offsets is None:
                found = search_arxiv(query, max_per_query)
            else:
                offset = page_offsets.get(query, 0)
                if offset is None:
                    continue
                page_size = min(max_per_query, MAX_PER_REQUEST)
                found = search_arxiv(query, page_size, start=offset)
                page_offsets[query] = offset + page_size if len(found) == page_size else None

            results.append((query, found))
            consecutive_failures = 0

            print(
                f"[arXiv] Found {len(found)} papers.",
                flush=True
            )

        except ConnectionError as error:

            problem = error
            consecutive_failures += 1

            print(
                f"[arXiv] Connection failed: {error}",
                flush=True
            )

            if consecutive_failures >= 2:
                print(
                    "[arXiv] Two consecutive connection failures. "
                    "Stopping search.",
                    flush=True
                )
                break

        except ValueError as error:

            problem = error

            print(
                f"[arXiv] Invalid query: {error}",
                flush=True
            )

            continue

    if queries and not results:
        raise ConnectionError(str(problem))

    papers = []
    seen = set(exclude_ids)

    for position in range(max_per_query):

        for query, result in results:

            if len(papers) >= max_total:
                return papers

            if position >= len(result):
                continue

            paper = result[position]

            if paper["arxiv_id"] in seen:
                continue

            seen.add(paper["arxiv_id"])
            paper["source"] = "search"
            if page_offsets is not None:
                paper["search_query"] = query
            papers.append(paper)

    return papers