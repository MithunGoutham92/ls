"""LS.5 Search: turns the research question into short search queries.

Function: build_queries(research_question)

Input:
    research_question (str): the question the review is about.
    Sample: "How do rain, fog and snow affect computer-vision systems for driving?"

Output (list of str): three to five queries. Each query is two to six words, and a paper matches the
    query only if it has every word. Retain the scientific subject and application.
    Sample: ["fog driving camera", "snow lidar detection", "rain autonomous perception"]

Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/search.py      Score it: python3 score.py search
"""
import re

import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

instruction = """You build precise academic searches from spoken research questions.
Ignore speech fillers. Preserve the actual scientific subject and application."""

context = """Generate 3 to 5 complementary queries, normally 2 to 4 words (up to 6 to preserve a scientific subject).
Every word in a query is ANDed; queries are ORed.
First identify the complete central subject, application and requested task.
EVERY query must retain enough of that subject AND application to rule out unrelated
fields using the same general method. Keep scientific compound names exactly as written in the question; never invent a new hyphenated name. Do not split a compound scientific subject
into generic fragments. Keep established hyphenated names intact when useful.
Vary secondary aspects, precise synonyms or established abbreviations across queries.
Use short noun phrases, omit question verbs and filler words. Do not invent an
intervention, algorithm or research direction absent from the question.
Do not require all secondary goals in every query. Prefer a broader query retaining
the central application over one containing only generic method or outcome words.
When the question asks how a SPECIFIC method/model/input helps an application,
retain BOTH that specific method and the application in every query. A query on
the application alone silently changes the review topic. Choose one compact core
phrase for the application and repeat it; vary only the requested tasks, method
synonyms or precision around it. Preserve causal treatment versus outcome roles.
Words such as large, advanced, useful and next-generation are secondary: never
use them in place of the named technique. Do not invent generalizations of a
specific model family just to shorten a query."""

examples = """Question: How do graph neural networks predict molecular solubility?
Output: {"queries": ["graph molecular solubility", "graph neural molecular properties", "message passing solubility"]}
Question: How do rain, fog and snow affect computer-vision systems for driving?
Output: {"queries": ["fog driving camera", "snow driving perception", "rain driving vision", "adverse weather autonomous perception"]}
These are illustrations, not mandatory vocabulary or fields."""

output_format = """Return only JSON: {"queries": ["first query", "second query", "third query"]}."""


def build_prompt(research_question):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Question: {research_question}
Output:</query>"""
    return prompt


def _query_anchors(question):
    """Keep noun phrases supplied by the question, using only language syntax.

    This is a guard against dropping the requested method or discovery target,
    not a vocabulary list for particular academic fields. Coordinated lists are
    left to the model because they can describe alternatives.
    """
    anchors = []
    subject = re.search(
        r"\b(?:how|what)\s+(?:can|could|do|does|would)\s+(.+?)\s+"
        r"(?:help|improve|learn|accelerate|predict|enable|affect|support|do)\b",
        question, re.I)
    if subject and not re.search(r"\bor\b|,", subject[1], re.I):
        anchors.extend(re.split(r"\band\b", subject[1], flags=re.I))
    target = re.search(
        r"\b(?:discovery|design|prediction|forecasting|detection)\s+of\s+"
        r"(.+?)(?=\s+(?:for|under|using|with|and\s+their)\b|[?.!]|$)",
        question, re.I)
    if target:
        anchors.append(target[1])
    glue = {"a", "an", "the", "in", "of", "increase", "efficient", "large",
            "new", "useful", "model", "models", "system", "systems", "event", "events"}
    return [terms for anchor in anchors
            if len(terms := [w for w in re.findall(r"[^\W_]+", anchor.casefold())
                             if w not in glue]) >= 2]


def _query_has_terms(query, terms):
    words = {w[:-1] if len(w) > 4 and w.endswith("s") else w
             for w in re.findall(r"[^\W_]+", query.casefold())}
    return all((w[:-1] if len(w) > 4 and w.endswith("s") else w) in words
               for w in terms)


def _compound_in_question(compound, question):
    def words(text):
        return " ".join(w[:-1] if len(w) > 4 and w.endswith("s") else w
                        for w in re.findall(r"[^\W_]+", text.casefold())
                        if w not in {"based", "assisted", "driven", "conditioned", "guided"})
    return words(compound) in words(question)


def _anchor_queries(queries, anchors, question):
    """Repair lost concepts using the user's words, never a guessed domain.

    Keep the model's complementary secondary terms when space permits. The
    shortest anchored query also supplies a less restrictive search alternative.
    """
    core = list(dict.fromkeys(word for terms in anchors for word in terms))
    names = re.findall(r"[\w]+(?:-[\w]+)+", question)
    base = " ".join(core)
    for name in names:
        base = re.sub(r"\b" + re.escape(name.replace("-", " ").casefold()) + r"\b",
                      name.casefold(), base)
    if len(base.split()) > 6:
        return queries
    repaired = []
    for query in queries:
        extra = [word for word in query.split()
                 if not _query_has_terms(base, re.findall(r"[^\W_]+", word.casefold()))]
        candidate = " ".join([base, *extra[:6-len(base.split())]])
        if candidate not in repaired:
            repaired.append(candidate)
    if base not in repaired:
        repaired.append(base)
    # Repeated repairs may collapse to one phrase. Use other actual question
    # terms to form distinct focused extensions; the core query remains broad.
    glue = {"how", "what", "can", "could", "do", "does", "and", "or", "the", "a", "an",
            "in", "on", "of", "for", "to", "from", "with", "umm", "uh", "so", "like", "you", "know"}
    for word in re.findall(r"[^\W_]+(?:-[^\W_]+)*", question.casefold()):
        if len(repaired) >= 3:
            break
        if word in glue or _query_has_terms(base, re.findall(r"[^\W_]+", word)):
            continue
        candidate = base + " " + word
        if len(candidate.split()) <= 6 and candidate not in repaired:
            repaired.append(candidate)
    return repaired[:5]


def build_queries(research_question):
    if not isinstance(research_question, str) or not research_question.strip():
        raise ValueError("research_question must be a nonempty string.")
    prompt = build_prompt(research_question)
    anchors = _query_anchors(research_question)
    # Preserve long scientific compound names instead of recombining fragments.
    # Ignore ordinary connective constructions such as "state-of-the-art".
    compounds_in_question = [term for term in re.findall(r"[\w]+(?:-[\w]+){2,}", research_question)
                             if not set(term.casefold().split("-")) & {"of", "the", "and", "to", "in"}]
    schema = {"type": "object", "properties": {"queries": {
        "type": "array", "minItems": 3, "maxItems": 5,
        "items": {"type": "string"}}}, "required": ["queries"]}
    for attempt in range(3):
        response = ollama.generate(model="llama3.2", prompt=prompt, format=schema,
                                   options={"num_predict": 400, "temperature": 0})
        answer = read_json(response["response"])
        queries = answer.get("queries")
        if isinstance(queries, list) and all(isinstance(q, str) for q in queries):
            queries = list(dict.fromkeys(" ".join(q.split()) for q in queries))
            missing_anchors = [terms for terms in anchors
                               if any(not _query_has_terms(q, terms) for q in queries)]
            if missing_anchors:
                queries = _anchor_queries(queries, anchors, research_question)
                if any(not _query_has_terms(q, terms) for terms in anchors for q in queries):
                    prompt += ("\nEvery query must retain these essential question concepts: "
                               + "; ".join(" ".join(terms) for terms in missing_anchors))
                    continue
            missing_names = [name for name in compounds_in_question if any(
                not set(name.casefold().split("-")) <= set(re.findall(r"\w+", q.casefold()))
                for q in queries)]
            if missing_names:
                prompt += ("\nEvery query must preserve the complete scientific name: "
                           + ", ".join(missing_names)
                           + ". You may keep its hyphens or use all its words; do not omit or rename any component.")
                continue
            compounds = [term for q in queries for term in re.findall(r"[\w]+(?:-[\w]+)+", q)
                         if term.casefold() not in research_question.casefold()
                         and not _compound_in_question(term, research_question)]
            if compounds:
                prompt += ("\nDo not invent or rename scientific compounds. These are unsupported: "
                           + ", ".join(compounds) + ". Use the question's exact compound names or plain-word synonyms.")
                continue
            if 3 <= len(queries) <= 5 and all(2 <= len(q.split()) <= 6 for q in queries):
                return queries
        prompt += "\nInvalid output. Return 3-5 distinct queries, each with 2-6 words retaining the subject and application."
    raise ValueError("The model did not return 3-5 usable search queries after 3 attempts.")


if __name__ == "__main__":
    question = input("Research question: ")
    print(build_queries(question))
