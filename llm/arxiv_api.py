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
    parse_arxiv_id(reference)             gets the arXiv ID out of a DOI           (job 1)
    fetch_paper(arxiv_id)                 asks arXiv for one paper by its ID       (job 1)
    title_match(title_a, title_b)         says how alike two titles are            (job 1)
    search_by_title(title, max_results)   finds papers by their title              (job 1)
    search_arxiv(query, max_results)      finds papers by keywords                 (job 2)
    find_papers(queries, exclude_ids)     runs many searches and joins the results (job 2)

Helper functions used only inside this file:
    ask_arxiv(params)                     sends a request to arXiv and reads the reply
    entry_to_paper(entry)                 turns one paper in the reply into a paper dict
    number_sentences(abstract)            numbers the sentences of an abstract
    simplify(text)                        makes text easy to compare

Each function below says what it does, why we need it, and how it works.

A paper is a dict:
    arxiv_id (str):   the arXiv ID, such as "1706.03762".
    title (str):      the title from arXiv.
    abstract (str):   the abstract from arXiv.
    link (str):       "https://arxiv.org/abs/" + arxiv_id.
    paper_text (str): the abstract, one numbered sentence per line ([S1], [S2], ...).
    source (str):     only set by find_papers, to "search".

If arXiv can't be reached (no internet, or arXiv is down), fetch_paper, search_arxiv and
search_by_title stop with a ConnectionError.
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
TRIES = 3
# When the last request was sent, so we know how long to wait before the next one.
last_request_time = 0.0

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
    """Gets the arXiv ID out of a DOI.

    What it does:
        Takes what the researcher typed for a paper, such as "10.48550/arXiv.1706.03762",
        and returns just the arXiv ID inside it: "1706.03762".

    Why we need it:
        arXiv can only look a paper up by its arXiv ID, not by its DOI. This is also our
        first check on a recommended paper: if no arXiv ID can be found in the text, the
        DOI cannot belong to an arXiv paper.

    How it works:
        It compares the text with the pattern REFERENCE above. It does not contact arXiv,
        so it cannot tell whether the paper exists. fetch_paper does that.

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
    """Sends one request to arXiv and returns the papers in its reply.

    What it does:
        Asks arXiv a question, such as "give me paper 1706.03762", and hands back the
        papers in the answer.

    Why we need it:
        Every other function in this file gets its papers through this one. Keeping the
        waiting and retrying in one place means no function can forget arXiv's rule of
        one request every 3 seconds.

    How it works:
        1. It builds a web address that contains the question.
        2. It waits, if needed, until 3 seconds have passed since the last request.
        3. It requests the address and reads arXiv's reply.
        4. If that fails, it tries again, up to 3 times in all.

    Input:
        params (dict): what to ask for, such as {"id_list": "1706.03762"}.

    Output:
        A list with one item for each paper in the reply. Each item is the part of the
        reply between <entry> and </entry>. The list is empty if arXiv found nothing.

    Stops with a ConnectionError if arXiv can't be reached after 3 tries.
    """
    # "global" lets this function change last_request_time, which is set outside it.
    global last_request_time
    # Build the full web address. urlencode writes the dict as "name=value&name=value"
    # and replaces characters a web address can't hold (a space becomes "+").
    url = API_URL + "?" + urllib.parse.urlencode(params)
    problem = None

    for attempt in range(TRIES):
        # Wait until 3 seconds have passed since the last request.
        wait = WAIT_SECONDS - (time.time() - last_request_time)
        if wait > 0:
            time.sleep(wait)
        last_request_time = time.time()

        try:
            # Request the address. Give up on this try if there is no answer in 30 seconds.
            with urllib.request.urlopen(url, timeout=30) as reply:
                xml_text = reply.read().decode("utf-8")
            # Read the XML and pick out every <entry>.
            return ET.fromstring(xml_text).findall(ATOM + "entry")
        except urllib.error.HTTPError as error:
            # arXiv answered with an error number. 400 means the ID is not written the
            # way arXiv IDs are, so there is no such paper.
            if error.code == 400:
                return []
            problem = error  # any other number: arXiv had a problem, so try again
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as error:
            problem = error  # no connection, no answer in time, or a reply we can't read

    raise ConnectionError("arXiv could not be reached: " + str(problem))


def number_sentences(abstract):
    """Puts a numbered label in front of each sentence of an abstract.

    What it does:
        Turns "Cameras fail in fog. We test a new sensor." into two lines:
            [S1] Cameras fail in fog.
            [S2] We test a new sensor.

    Why we need it:
        When the AI model says something about a paper, we ask it to name the sentence
        that backs it up, such as "S2". Our code can then check that the sentence really
        exists. This is how we stop the model from making things up.

    How it works:
        It splits the abstract into sentences with split_sentences (from utils.py) and
        writes [S1], [S2], ... in front of them, one sentence per line.

    Input:
        abstract (str): the abstract as one piece of text.

    Output:
        The numbered abstract (str). The rest of the project calls this paper_text.
    """
    lines = []
    for number, sentence in enumerate(split_sentences(abstract), start=1):
        lines.append("[S" + str(number) + "] " + sentence)
    return "\n".join(lines)


def entry_to_paper(entry):
    """Turns one paper in arXiv's reply into a paper dict.

    What it does:
        Picks the ID, title and abstract out of arXiv's reply and puts them into a dict
        that the rest of the program can use.

    Why we need it:
        arXiv's reply is written in XML, with far more detail than we need. The rest of
        the program should not have to know what the reply looks like.

    How it works:
        1. It reads the <id>, <title> and <summary> (the abstract) of the entry.
        2. It tidies the title and abstract onto one line each.
        3. It cuts the arXiv ID out of the <id> and drops the version number.
        4. It builds the link and the numbered abstract (paper_text).

    Input:
        entry: one item from the list that ask_arxiv returns.

    Output:
        A paper dict (described at the top of this file).
        None if the entry is not a paper. (When something goes wrong, arXiv can send an
        entry that holds an error message where the paper should be.)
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
    """Asks arXiv for one paper by its ID.

    What it does:
        Looks up a single paper and returns its real title, abstract and link.

    Why we need it:
        This is how we check that a recommended paper exists. If arXiv has no paper with
        the ID, the DOI is broken. If it has one, we use arXiv's title and abstract, not
        what the researcher typed, because the researcher's details may be wrong.

    How it works:
        It asks arXiv for the ID through ask_arxiv. No paper in the reply means the paper
        does not exist. Otherwise it turns the reply into a paper dict.

    Input:
        arxiv_id (str): an ID from parse_arxiv_id, such as "1706.03762".

    Output:
        A paper dict, or None if arXiv has no paper with this ID.

    Stops with a ConnectionError if arXiv can't be reached. This is different from
    "the paper does not exist": the caller must not call the DOI broken in that case.
    """
    # "id_list" asks arXiv for the paper with this ID.
    entries = ask_arxiv({"id_list": arxiv_id})
    if not entries:
        return None
    return entry_to_paper(entries[0])


def search_arxiv(query, max_results=10):
    """Searches arXiv for papers that contain all of the given keywords.

    What it does:
        Sends a few keywords to arXiv and returns the papers it finds, best match first.

    Why we need it:
        The researcher's recommended papers may not answer their question, and there may
        be none at all. This is how the program finds papers of its own.

    How it works:
        1. It splits the query into words.
        2. It asks arXiv for papers that contain every one of those words.
        3. It turns each paper in the reply into a paper dict.

    Input:
        query (str): a few keywords, such as "snow vehicle detection".
        max_results (int): the most papers to return.

    Output:
        A list of paper dicts, best match first. An empty list if nothing matches.

    Stops with a ConnectionError if arXiv can't be reached.
    """
    # Split the query into words, keeping only letters and digits.
    words = re.findall(r"[A-Za-z0-9]+", query)
    if not words:
        return []
    # "snow vehicle detection" becomes "all:snow AND all:vehicle AND all:detection".
    # "all:" tells arXiv to look for the word anywhere: title, abstract, authors.
    # "AND" means the paper must have every word.
    search_query = " AND ".join("all:" + word for word in words)

    entries = ask_arxiv({
        "search_query": search_query,
        "start": 0,                   # begin with the first result
        "max_results": max_results,
        "sortBy": "relevance",        # best match first
    })

    papers = []
    for entry in entries:
        paper = entry_to_paper(entry)
        if paper:
            papers.append(paper)
    return papers


def simplify(text):
    """Makes text easy to compare: small letters and digits only, with single spaces.

    What it does:
        "Modular $A_4$ Symmetry" and "modular A₄ symmetry" both become
        "modular a 4 symmetry".

    Why we need it:
        The same title can be typed in many ways. arXiv stores maths in a notation
        called LaTeX, so a title shown on its website as "A₄" arrives here as "$A_4$",
        and a researcher will probably type "A4". Without this step the program would
        think those are different titles.

    How it works:
        It replaces special characters with plain ones, drops accents, makes all letters
        small, and turns everything that is not a letter or digit into a space.

    Input:
        text (str): any text, usually a title.

    Output:
        The simplified text (str). Use it only for comparing, never for showing.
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

    What it does:
        Compares two titles and gives a number. 0.9 or more means they are almost
        certainly the same title.

    Why we need it:
        To tell the researcher when the title they gave does not match the real title
        on arXiv, and to pick the right paper out of the results of a title search.

    How it works:
        It simplifies both titles (see simplify), so capital letters, punctuation and
        accents are ignored, then measures how much of the text they share.

    Input:
        title_a (str), title_b (str): the two titles.

    Output:
        A number from 0 to 1.
    """
    return difflib.SequenceMatcher(None, simplify(title_a), simplify(title_b)).ratio()


def search_by_title(title, max_results=5):
    """Finds papers by their title.

    What it does:
        Takes a title, or most of one, and returns the arXiv papers with the closest
        titles, closest first.

    Why we need it:
        Sometimes we have a title but no working DOI. This lets us still find the paper.

    How it works:
        1. It simplifies the title and splits it into words.
        2. It asks arXiv for papers whose title contains every one of those words.
        3. It puts the results in order, closest title first, using title_match.

    Input:
        title (str): a paper's title, or most of it. Small differences are fine:
            capital letters, punctuation, and maths typed as "A4" in place of "$A_4$".
        max_results (int): the most papers to return.

    Output:
        A list of paper dicts, closest title first. An empty list if nothing matches.
        The first paper is only the closest one arXiv has. Check it with
        title_match(title, paper["title"]) before treating it as the paper you wanted.

    Stops with a ConnectionError if arXiv can't be reached.
    """
    # "ti:" tells arXiv to look in titles only. Words under 3 letters ("is", "a", "4")
    # are left out, because arXiv finds nothing when they are in the search.
    words = [word for word in simplify(title).split() if len(word) >= 3]
    if not words:
        return []
    search_query = " AND ".join("ti:" + word for word in words)

    entries = ask_arxiv({
        "search_query": search_query,
        "start": 0,                   # begin with the first result
        "max_results": max_results,
        "sortBy": "relevance",        # best match first
    })

    papers = []
    for entry in entries:
        paper = entry_to_paper(entry)
        if paper:
            papers.append(paper)

    # Put the paper whose title is closest to the one asked for first.
    # "key" gives the number to sort by; "reverse=True" puts the highest number first.
    papers.sort(key=lambda paper: title_match(title, paper["title"]), reverse=True)
    return papers


def find_papers(queries, exclude_ids, max_per_query=10, max_total=30):
    """Runs every search query and joins the results into one list.

    What it does:
        Searches arXiv once for each query and returns one combined list of papers,
        with no paper listed twice.

    Why we need it:
        One search is rarely enough, so the program makes several queries for the same
        question. The same paper often turns up for more than one query, and some of the
        papers may be ones the researcher already gave us. The next step uses the AI
        model on every paper in the list, which is slow, so the list is kept short and
        free of repeats.

    How it works:
        1. It calls search_arxiv for each query. If one query fails, it carries on with
           the others.
        2. It takes the first result of every query, then the second of every query, and
           so on, skipping papers it already has.
        3. It stops when the list is full (max_total).

    Input:
        queries (list of str): search queries, such as the output of build_queries.
            Each query is a few keywords.
        exclude_ids (set of str): arXiv IDs we already have. These papers are left out.
            A set is like a list in which each value appears only once. Pass set() if
            there are none.
        max_per_query (int): the most results to take from each query.
        max_total (int): the most papers to return altogether.

    Output:
        A list of paper dicts with "source" set to "search". No paper appears twice.

    Stops with a ConnectionError only if arXiv could not be reached for any of the queries.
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
    seen = set(exclude_ids)  # the IDs to leave out; each paper we keep is added to it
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
