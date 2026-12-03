
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
import re
import ssl

import certifi


ARXIV_API_URL = "https://export.arxiv.org/api/query"

NAMESPACE = {
    "atom": "http://www.w3.org/2005/Atom"
}


def extract_arxiv_id(identifier):
    """
    Extract an arXiv ID from:
    - 10.48550/arXiv.1706.03762
    - arXiv:1706.03762
    - https://arxiv.org/abs/1706.03762
    - 1706.03762
    """

    identifier = str(identifier).strip()

    # DOI format
    identifier = re.sub(
        r"^https?://doi\.org/",
        "",
        identifier,
        flags=re.IGNORECASE
    )

    identifier = re.sub(
        r"^10\.48550/arxiv\.",
        "",
        identifier,
        flags=re.IGNORECASE
    )

    # arXiv URL format
    identifier = re.sub(
        r"^https?://arxiv\.org/(abs|pdf)/",
        "",
        identifier,
        flags=re.IGNORECASE
    )

    # arXiv: prefix
    identifier = re.sub(
        r"^arxiv:",
        "",
        identifier,
        flags=re.IGNORECASE
    )

    identifier = identifier.strip().rstrip("/")

    # Remove version suffix for consistent identification
    identifier = re.sub(r"v\d+$", "", identifier)

    # New arXiv ID or old-style ID
    pattern = r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})"

    match = re.fullmatch(pattern, identifier, flags=re.IGNORECASE)

    if match:
        return match.group(1)

    return None


def parse_arxiv_response(xml_data):

    root = ET.fromstring(xml_data)

    papers = []

    for entry in root.findall("atom:entry", NAMESPACE):

        paper_url = entry.findtext(
            "atom:id",
            default="",
            namespaces=NAMESPACE
        ).strip()

        arxiv_id = extract_arxiv_id(paper_url)

        paper = {
            "arxiv_id": arxiv_id,

            "title": entry.findtext(
                "atom:title",
                default="",
                namespaces=NAMESPACE
            ).strip(),

            "abstract": entry.findtext(
                "atom:summary",
                default="",
                namespaces=NAMESPACE
            ).strip(),

            "published": entry.findtext(
                "atom:published",
                default="",
                namespaces=NAMESPACE
            ),

            "authors": [
                author.findtext(
                    "atom:name",
                    default="",
                    namespaces=NAMESPACE
                )
                for author in entry.findall(
                    "atom:author",
                    NAMESPACE
                )
            ],

            "url": paper_url
        }

        papers.append(paper)

    return papers


def request_arxiv(params):

    url = ARXIV_API_URL + "?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LitScout/1.0"}
    )

    # Keep system/custom trust settings and add a portable public CA bundle.
    # Hostname and certificate-chain verification remain enabled.
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    context.set_alpn_protocols(["http/1.1"])

    try:
        with urllib.request.urlopen(request, timeout=30, context=context) as response:
            xml_data = response.read()
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise ConnectionError(
                "Could not verify arXiv's HTTPS certificate. Update certifi in the "
                "active Python environment. If your network uses a private CA, "
                "configure its trusted CA bundle with SSL_CERT_FILE. "
                "Certificate verification has not been disabled."
            ) from error
        raise

    return parse_arxiv_response(xml_data)


def search_arxiv(queries, max_results=50):
    """
    Search arXiv using generated research queries.
    """

    query_conditions = []

    for query in queries:

        words = query.split()

        if not words:
            continue

        condition = " AND ".join(
            f"all:{word}" for word in words
        )

        query_conditions.append(f"({condition})")

    if not query_conditions:
        return []

    search_query = " OR ".join(query_conditions)

    params = {
        "search_query": search_query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending"
    }

    return request_arxiv(params)


def get_papers_by_ids(arxiv_ids):
    """
    Retrieve specific papers using their arXiv IDs.
    """

    valid_ids = []

    for identifier in arxiv_ids:

        arxiv_id = extract_arxiv_id(identifier)

        if arxiv_id and arxiv_id not in valid_ids:
            valid_ids.append(arxiv_id)

    if not valid_ids:
        return []

    params = {
        "id_list": ",".join(valid_ids)
    }

    return request_arxiv(params)


def verify_recommended_papers(recommended_papers):
    """
    Verify user-provided recommended papers.

    Each item can be:
    - A DOI string
    - A dictionary containing a DOI
    """

    identifiers = []
    original_items = []

    for item in recommended_papers:

        if isinstance(item, str):
            doi = item

        elif isinstance(item, dict):
            doi = item.get("doi", "")

        else:
            doi = ""

        arxiv_id = extract_arxiv_id(doi)

        original_items.append({
            "input": item,
            "arxiv_id": arxiv_id
        })

        if arxiv_id:
            identifiers.append(arxiv_id)

    retrieved_papers = get_papers_by_ids(identifiers)

    paper_lookup = {
        paper["arxiv_id"]: paper
        for paper in retrieved_papers
        if paper["arxiv_id"]
    }

    verified_results = []

    for item in original_items:

        arxiv_id = item["arxiv_id"]

        if not arxiv_id or arxiv_id not in paper_lookup:

            verified_results.append({
                "input": item["input"],
                "status": "broken",
                "paper": None
            })

        else:

            verified_results.append({
                "input": item["input"],
                "status": "verified",
                "paper": paper_lookup[arxiv_id]
            })

    return verified_results


def filter_papers(papers, queries, min_score=2):
    """
    Preliminary keyword filtering.
    This is NOT the final semantic relevance ranking.
    """

    filtered_papers = []

    keywords = set()

    for query in queries:
        for word in query.lower().split():
            keywords.add(word)

    for paper in papers:

        text = (
            paper["title"] + " " +
            paper["abstract"]
        ).lower()

        score = sum(
            1 for word in keywords
            if word in text
        )

        paper["relevance_score"] = score

        if score >= min_score:
            filtered_papers.append(paper)

    filtered_papers.sort(
        key=lambda paper: paper["relevance_score"],
        reverse=True
    )

    return filtered_papers


def remove_duplicates(papers):
    """
    Remove duplicate papers using arXiv IDs.
    """

    unique_papers = {}
    
    for paper in papers:

        arxiv_id = paper.get("arxiv_id")

        if arxiv_id:
            unique_papers[arxiv_id] = paper

    return list(unique_papers.values())


if __name__ == "__main__":

    test_queries = [
        "fog driving camera",
        "snow lidar detection"
    ]

    # Test 1: Search new papers
    results = search_arxiv(test_queries)

    print(f"Found {len(results)} papers")

    # Test 2: Verify recommended papers
    recommended = [
        "10.48550/arXiv.1706.03762",
        "10.48550/arXiv.2101.99999"
    ]

    verified = verify_recommended_papers(recommended)

    for result in verified:

        print("\nInput:", result["input"])
        print("Status:", result["status"])

        if result["paper"]:
            print("Title:", result["paper"]["title"])
            print("URL:", result["paper"]["url"])
