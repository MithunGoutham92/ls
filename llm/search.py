"""Generate arXiv search keywords from a research question using local Ollama.

This module only creates keyword queries; it does not contact arXiv.
"""

import json
import re

import ollama

MODEL = "llama3.2"
MAX_ATTEMPTS = 3

# Request a stable response shape from Ollama.
QUERY_SCHEMA = {
    "type": "object",
    "properties": {
        "queries": {
            "type": "array",
            "items": {"type": "string"},
        }
    },
    "required": ["queries"],
    "additionalProperties": False,
}

_STOP_WORDS = {
    "a", "about", "an", "and", "are", "as", "at", "be", "because", "by",
    "can", "could", "did", "do", "does", "for", "from", "had", "has", "have",
    "how", "i", "in", "into", "is", "it", "its", "may", "might", "of", "on",
    "or", "our", "should", "that", "the", "their", "them", "there", "these",
    "they", "this", "those", "to", "was", "we", "were", "what", "when", "where",
    "which", "who", "why", "will", "with", "would", "used", "use", "using",
    "identify", "identifying", "potential",
}
_BOOLEAN_WORDS = {"and", "or", "not"}


def _build_prompt(question):
    """Build a topic-independent prompt for generating focused search queries."""
    return f'''Create keyword queries for finding academic papers on arXiv.

Return only a JSON object with exactly one key, "queries". Its value must be a
list of exactly 4 distinct query strings. Do not return markdown or explanations.

Each query must:
- contain 2 to 5 words
- use lowercase words and no punctuation
- not contain the standalone words and, or, or not
- be useful for searching paper titles and abstracts

Query quality rules:
- In every query, name the distinctive subject from the question or a standard
  synonym for it. Keep multiword terms together. General fields such as astronomy
  or medicine alone are too broad when the question names a specific subject.
- Put the subject and the exact research aim in the first query. Vary methods
  or secondary constraints across the other queries while preserving the subject.
- Make queries varied using close synonyms, established technical terms, or
  alternate phrasings of the same research topic.
- Keep every query focused on the question. Do not switch to a neighboring topic
  just because it shares a word. For example, antibiotic resistance detection
  is not the same topic as machine-learning-based antibiotic discovery.
- Do not add unsupported populations, methods, settings, or outcomes.
- Apply these rules to any research topic, not only the examples.

Example input: How is machine learning used to identify potential new antibiotics?
Example output: {{"queries": ["machine learning antibiotic discovery", "computational antimicrobial discovery", "antibiotic compound screening", "antimicrobial activity prediction"]}}

Example input: How do self-driving cars detect pedestrians in heavy rain?
Example output: {{"queries": ["pedestrian detection heavy rain", "pedestrian recognition adverse weather", "automotive pedestrian detection rain", "pedestrian sensing rainy conditions"]}}

Research question: {question}
'''


def _validate_queries(queries):
    """Validate, normalize, and return 3 to 5 unique keyword queries."""
    if not isinstance(queries, list) or not 3 <= len(queries) <= 5:
        raise ValueError("The response must contain a JSON list of 3 to 5 queries.")

    cleaned = []
    seen = set()
    for query in queries:
        if not isinstance(query, str):
            raise ValueError("Every query must be text.")

        query = " ".join(query.strip().lower().split())
        words = query.split()
        if not 2 <= len(words) <= 5:
            raise ValueError(f"Each query must contain 2 to 5 words: {query!r}")
        if any(not re.fullmatch(r"[a-z0-9]+", word) for word in words):
            raise ValueError(f"Queries must use words without punctuation: {query!r}")
        if any(word in _BOOLEAN_WORDS for word in words):
            raise ValueError(f"Queries must not contain and/or/not: {query!r}")
        if query in seen:
            raise ValueError(f"Queries must be distinct; duplicate: {query!r}")

        seen.add(query)
        cleaned.append(query)

    return cleaned


def _get_response_text(response):
    """Get generated text from an Ollama response dict or response object."""
    if isinstance(response, dict):
        text = response.get("response")
    else:
        text = getattr(response, "response", None)

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Ollama returned an empty or invalid response.")
    return text.strip()


def _parse_query_response(raw_text):
    """Parse the required JSON object, tolerating a bare JSON list too."""
    parsed = json.loads(raw_text)

    # Occasionally a model returns JSON encoded as a JSON string.
    if isinstance(parsed, str):
        parsed = json.loads(parsed)

    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict) and isinstance(parsed.get("queries"), list):
        return parsed["queries"]

    raise ValueError(
        "Ollama must return a JSON object with a 'queries' list "
        "(or a JSON list of query strings)."
    )


def build_queries(question, *, earlier_queries=(), rejection_reasons=()):
    """Return validated initial queries or generate alternatives for a shortfall.

    Raises ValueError after MAX_ATTEMPTS failed attempts.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string.")

    prompt = _build_prompt(question.strip())
    earlier_keys = {tuple(sorted(query.split())) for query in earlier_queries}
    if earlier_queries:
        prompt += (
            "\nThis is a follow-up search. Use new queries that preserve the exact research "
            "subject and task. Try standard academic terminology, relevant methods, or fewer "
            "secondary constraints. Do not repeat or just reorder any prior query. "
            "Use screening feedback to avoid adjacent topics."
            f"\nQueries already tried: {json.dumps(list(earlier_queries))}"
            f"\nExamples of why earlier papers did not fit: {json.dumps(list(rejection_reasons))}"
        )
    last_error = None

    for attempt in range(MAX_ATTEMPTS):
        try:
            response = ollama.generate(
                model=MODEL,
                prompt=prompt,
                format=QUERY_SCHEMA,
                options={"temperature": 0},
            )
            queries = _parse_query_response(_get_response_text(response))
            validated = _validate_queries(queries)
            fresh = [query for query in validated if tuple(sorted(query.split())) not in earlier_keys]
            if fresh:
                return fresh
            raise ValueError("The follow-up repeated the previous search queries.")
        except Exception as error:
            last_error = error
            if attempt < MAX_ATTEMPTS - 1:
                prompt += (
                    "\nThe previous response was invalid. Return exactly one JSON object "
                    "with a 'queries' array containing 4 distinct query strings. Each "
                    "query must contain 2 to 5 lowercase words, no punctuation, and "
                    "no standalone and/or/not. Keep all queries focused on the exact "
                    "research topic; do not substitute a neighboring topic."
                )

    raise ValueError(
        f"Could not generate valid search queries after {MAX_ATTEMPTS} attempts: "
        f"{last_error}"
    ) from last_error


def fallback_query(question):
    """Create one simple query from meaningful words, without calling the LLM."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string.")

    words = re.findall(r"[a-z0-9]+", question.lower())
    keywords = [
        word for word in words
        if word not in _STOP_WORDS and word not in _BOOLEAN_WORDS
    ]
    if not keywords:
        keywords = [word for word in words if word not in _BOOLEAN_WORDS]
    if not keywords:
        raise ValueError("Could not find usable keywords in the question.")

    return " ".join(keywords[:5])


if __name__ == "__main__":
    while True:
        question = input("Research question (or 'quit'): ").strip()
        if question.lower() in {"quit", "exit"}:
            break
        if not question:
            print("Please enter a non-empty question.")
            continue

        try:
            for index, query in enumerate(build_queries(question), start=1):
                print(f"{index}. {query}")
        except ValueError as error:
            print(f"Query generation failed: {error}")
            try:
                print("Fallback query:", fallback_query(question))
            except ValueError as fallback_error:
                print("Fallback query failed:", fallback_error)