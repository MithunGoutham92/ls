"""LitScout entry point: interactive native tool calls and JSON batch reports."""
import argparse
import json
import re

from llm.paper_comparison import compare_papers, comparison_hint, is_comparison_request, selected_ranks


# Native tool calling for interactive conversation; deterministic reports for batch.

MODEL = "llama3.2"
TOOL_SCHEMAS = [{"type": "function", "function": {
    "name": "research", "description": "Find and analyze up to five relevant academic papers, returning a detailed report.",
    "parameters": {"type": "object", "properties": {
        "question": {"type": "string"}}, "required": ["question"]}
}}]
SYSTEM_PROMPT = """
You are an intent classifier for an academic research
assistant called LitScout.
Classify the latest user message into exactly one category: NEW_RESEARCH, FOLLOW_UP, GENERAL_CHAT

NEW_RESEARCH:
- A new academic question.
- A different research topic.
- An explicit request to find academic papers.
- A request for additional papers on an existing topic.

FOLLOW_UP:
- A question about previously retrieved papers.
- A request to explain, simplify, or compare existing
  research results.
- A continuation of a previous academic explanation.

GENERAL_CHAT:
- Greetings.
- Gratitude.
- Acknowledgments.
- Casual conversation.

IMPORTANT:
An existing research topic does not mean that every
subsequent question is a follow-up.

Determine whether the latest message introduces a
different topic or requests additional literature.

Gratitude combined with a research request should be
classified according to the research request, not
the gratitude.

EXAMPLES:[

Input: "How to prevent heart attack?"
Output: NEW_RESEARCH

Input: "Find me some essays."
Output: NEW_RESEARCH

Input: "Can you explain essay 4?"
Output: FOLLOW_UP

Input: "Why did they use this method?"
Output: FOLLOW_UP

Input:"Thank you so much!"
Output: GENERAL_CHAT

Input: "Great, explain it in more detail."
Output: FOLLOW_UP

Input: "Great, find me five more papers."
Output: NEW_RESEARCH

Input: "My professor asked me to study data chunking."
Output: NEW_RESEARCH

Input: "I want to know about data chunking! Find me some essays about it!"
Output: NEW_RESEARCH

Input: "Tell me about Hamiltonian mechanics."
Output: NEW_RESEARCH

Input: "Can you explain the equation in paper 2?"
Output: FOLLOW_UP

Input: "I am a student who just started learning. Explain essay 3 in plain words."
Output: FOLLOW_UP

Input: "Thanks! Now find me papers about robotics."
Output: NEW_RESEARCH

Input: "That makes sense."
Output: GENERAL_CHAT

Input: "Compare paper 1 and paper 2."
Output: FOLLOW_UP

Input: "I want to change research topic to robotics"
Output: NEW_RESEARCH

Return only the category name.
Do not explain your classification.

"""

def load_dependencies():
    global ollama, run, format_report, _read_requests, TOP_N, AUDIENCE, grade_papers, extract, summarize, explain, add_topic_overview
    import ollama
    from research_pipeline import (run, format_report, _read_requests, TOP_N, AUDIENCE, grade_papers, extract, summarize, explain, add_topic_overview)


class LitScout:
    def __init__(self):
        load_dependencies()
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.tools = {"research": self.research}
        self.latest_report = None
        self.research_history = []
        self.last_research_question = ""

    def research(self, question: str) -> str:
        return run(question)

    def remember_report(self, report):
        self.latest_report = report
        self.research_history.append(report)
        self.last_research_question = report.get("original_question", "")

    def _reply(self, content):
        self.messages.append({"role": "assistant", "content": content})
        return content

    def _history(self):
        return [m for m in self.messages[1:] if m.get("role") in ("user", "assistant") and m.get("content") and not m.get("tool_calls")][-8:]

    @staticmethod
    def requested_ranks(question):
        q = question.lower()
        numbers = re.findall(r"\b(?:essays?|papers?|articles?|stud(?:y|ies))\s*#?\s*(\d+)\b", q)
        ordinals = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
        numbers += [ordinals[x] for x in re.findall(r"\b(first|second|third|fourth|fifth)\s+(?:essay|paper|article|study)\b", q)]
        return list(dict.fromkeys(int(n) for n in numbers))

    def answer_from_memory(self, question, intent):
        papers = (self.latest_report or {}).get("ranking", [])
        ranks = self.requested_ranks(question)
        # Use the same rank printed in the report, not a zero-based index.
        by_rank = {int(p.get("rank", i)): p for i, p in enumerate(papers, 1)}
        if ranks and any(n not in by_rank for n in ranks):
            return self._reply(f"The requested paper is unavailable. Available ranks: {', '.join(map(str, sorted(by_rank))) or 'none'}.")
        if intent == "FOLLOW_UP" and not papers and re.search(r"\b(?:essay|paper|article|study)\b", question.lower()):
            return self._reply("There are no papers in the current research results. Ask me to find papers first.")
        evidence = [dict(by_rank[n], rank=n) for n in ranks] if ranks else [dict(p, rank=n) for n, p in by_rank.items()] if intent == "FOLLOW_UP" else []
        # Explicit references override older paper discussions. Keep other
        # follow-ups conversational, with their existing history.
        history = [] if ranks else self._history()[:-1]
        context = {"topic": self.last_research_question, "requested_ranks": ranks, "papers": evidence, "question": question}
        prompt = """You are LitScout. Answer naturally using the supplied abstracts.
The requested_ranks field is authoritative. Python has already selected the exact papers.
Never renumber papers or interpret rank as a list index.
If requested_ranks is [4] and papers contains one item with rank 4, explain Essay 4, not Essay 1 or 3.
If requested_ranks is [5], explain the supplied rank 5 even when it is the only item.
Explain in detail using the abstract and extracted information by default. Full text is not required.
Do not invent papers, citations, URLs, authors or results. Distinguish abstract evidence from interpretation.
For a single explicitly selected paper, write the explanation body only; Python adds the exact rank and title.
Do not list new papers."""
        response = ollama.chat(model=MODEL, messages=[{"role":"system", "content":prompt}, *history, {"role":"user", "content":json.dumps(context, ensure_ascii=False, default=str)}], options={"temperature":0,"num_ctx":16384})
        content = response["message"]["content"]
        if len(ranks) == 1:
            n = ranks[0]
            content = f"Essay {n}: {by_rank[n].get('title', 'Untitled paper')}\n\n{content}"
        return self._reply(content)

    def compare_recommendations(self, question):
        self.messages.append({"role": "user", "content": question})
        papers = (self.latest_report or {}).get("ranking", [])
        if len(papers) < 2:
            return self._reply("Find at least two recommended papers before comparing them.")
        ranks = selected_ranks(question)
        if not 2 <= len(ranks) <= 3 or any(not 1 <= rank <= len(papers) for rank in ranks):
            return self._reply(f"Choose two or three different paper ranks from 1 to {len(papers)}. "
                               + comparison_hint(len(papers)))
        try:
            result = compare_papers(self.latest_report, ranks, MODEL)
        except (ollama.ResponseError, ConnectionError, ValueError, KeyError, TypeError):
            return self._reply("I couldn't generate a comparison with valid abstract references. Try again.")
        return self._reply(result)

    def _finish_research(self, report, *, offer_comparison=False):
        self.remember_report(report)
        # The deterministic report is the only paper list shown to the user.
        output = format_report(report)
        hint = comparison_hint(len(report.get("ranking", []))) if offer_comparison else ""
        return self._reply(f"{output}\n\n{hint}" if hint else output)

    def classify_intent(self, question):
        q = question.strip().lower()
        if self.requested_ranks(question) and re.search(r"\b(?:explain|describe|summarize|compare|tell me|show me)\b", q) and not re.search(r"\b(?:find|search|retrieve|new topic|change topic|switch topic)\b", q):
            return "FOLLOW_UP"
        if re.search(r"\b(?:change|changing|switch|switching)\b.{0,40}\b(?:topic|subject)\b|\b(?:new|different|another)\s+(?:research\s+)?topic\b|\b(?:find|search|retrieve|look for|recommend|suggest|show|give|provide)\b.{0,100}\b(?:papers?|essays?|articles?|studies|literature|publications?)\b", q) and not re.search(r"\b(?:do not|don't|without)\s+(?:find|search|retrieve|look for)\b", q):
            return "NEW_RESEARCH"
        if re.search(r"\b(?:essay|paper|article|study)\s*#?\s*\d+\b|\b(?:first|second|third|fourth|fifth|last)\s+(?:essay|paper|article|study)\b", q):
            return "FOLLOW_UP"
        if re.fullmatch(r"(?:thank(?:s| you)(?: so much| very much| a lot)?(?:[, ]+i (?:really )?appreciate (?:it|that))?|many thanks|hi|hello|hey|good morning|good evening|bye|goodbye|ok(?:ay)?|great|awesome|got it|understood|nice|cool)[.!?\s]*", q):
            return "GENERAL_CHAT"
        if self.latest_report is None and re.match(r"(?:how|what|why|which|when|where|explain|tell me about|i want to learn)\b", q) and not re.search(r"\b(?:you|your|litscout)\b", q):
            return "NEW_RESEARCH"
        prompt = """Return exactly NEW_RESEARCH, FOLLOW_UP or GENERAL_CHAT. NEW_RESEARCH: substantive academic question without existing research, new subject, or request for literature. FOLLOW_UP: explanation or comparison of current evidence or continuation of current topic. GENERAL_CHAT: greetings, gratitude, casual conversation or questions about the assistant. A new subject is NEW_RESEARCH even without the words change topic. Do not answer the question."""
        try:
            response = ollama.chat(model=MODEL, messages=[{"role":"system","content":prompt},{"role":"user","content":json.dumps({"current_topic":self.last_research_question,"recent_conversation": [{"role":m["role"],"content":m["content"][:600]} for m in self._history()[-4:]],"latest_question":question},ensure_ascii=False)}], options={"temperature":0})
            label = response["message"]["content"].strip().upper().strip("` .\n")
        except Exception:
            label = ""
        return label if label in {"NEW_RESEARCH","FOLLOW_UP","GENERAL_CHAT"} else ("FOLLOW_UP" if self.latest_report is not None else "NEW_RESEARCH")

    def needs_research(self, question):
        return self.classify_intent(question) == "NEW_RESEARCH"

    def chat(self, question: str) -> str:
        if is_comparison_request(question):
            return self.compare_recommendations(question)
        intent = self.classify_intent(question)
        self.messages.append({"role":"user","content":question})
        if intent != "NEW_RESEARCH":
            return self.answer_from_memory(question, intent)
        # Ask for a standalone research question via native tool calling.
        # Never display the model's speculative answer or execute multiple searches.
        target = question
        generic = re.fullmatch(r"(?:please\s+)?(?:find|search for|look for|recommend|show|give)(?:\s+me)?(?:\s+some|\s+more|\s+new)?\s+(?:papers|essays|articles|studies|literature)[.!?\s]*", question.lower().strip())
        if generic and self.last_research_question:
            target = self.last_research_question
        elif generic:
            return self._reply("What research topic would you like me to search for?")
        else:
            # Keep explicit topic text authoritative rather than accepting a model rewrite.
            target = re.sub(r"^.*?\b(?:change|switch)\s+(?:my\s+)?(?:research\s+)?topic\s+to\s+", "", target, flags=re.I)
            target = re.sub(r"[.!?\s]+(?:please\s+)?(?:find|show|give|recommend)\s+me\s+(?:some\s+)?(?:papers|essays|articles|studies)[.!?\s]*$", "", target, flags=re.I)
        try:
            response = ollama.chat(model=MODEL, messages=[{"role":"system","content":"Call research once for the latest request. Preserve its subject."},{"role":"user","content":target}], tools=TOOL_SCHEMAS, options={"temperature":0})
            calls = response["message"].get("tool_calls") or []
        except Exception:
            calls = []
        # Python owns the topic and guarantees execution even if tool calling fails.
        function = self.tools["research"] if any(c["function"]["name"] == "research" for c in calls) else self.research
        self.latest_report = None
        self.last_research_question = target
        report = function(target)
        return self._finish_research(report, offer_comparison=True)

    def batch_research(self, question, papers, supplied):
        self.messages.append({"role":"user","content":question})
        report = analyze_supplied(question, supplied) if supplied is not None else run(question, papers)
        return self._finish_research(report)


def analyze_supplied(question, papers):
    """Analyze supplied papers without searching; retain original abstracts and URLs."""
    warnings = []
    candidates = []
    for index, entry in enumerate(papers, 1):
        if not isinstance(entry, dict):
            raise ValueError("Each supplied paper must be an object.")
        text = entry.get("paper_text") or entry.get("abstract") or entry.get("content")
        link = entry.get("link") or entry.get("url") or entry.get("URL")
        if not isinstance(text, str) or not text.strip() or not isinstance(link, str) or not link.strip():
            raise ValueError(f"Paper {index} requires content and URL.")
        candidates.append(dict(entry, paper_text=text, link=link, source="user", id=str(index)))
    grades = grade_papers(question, candidates, "paper_text")
    for index, paper in enumerate(candidates, 1):
        paper.update(grades.get(index, {"grade": None, "reason": "Relevance grading unavailable."}))
    ranked = sorted(candidates, key=lambda p: p["grade"] if p["grade"] is not None else -1, reverse=True)[:TOP_N]
    for index, paper in enumerate(ranked, 1):
        paper["rank"] = index
        for key, function in (("details", extract), ("summary", summarize)):
            try:
                paper[key] = function(paper["paper_text"])
            except Exception as error:
                warnings.append(f"Paper {index}: {key} failed ({error})")
        try:
            paper.update(explain(paper["paper_text"], AUDIENCE))
        except Exception as error:
            warnings.append(f"Paper {index}: explanation failed ({error})")
    topic_overview = add_topic_overview(question, ranked, warnings)
    return {"original_question": question, "clarified_question": question,
            "is_clear": True, "ranking": ranked, "warnings": warnings,
            "topic_overview": topic_overview}


def main():
    print("Starting LitScout...", flush=True)
    load_dependencies()
    parser = argparse.ArgumentParser(description="LitScout research assistant")
    parser.add_argument("request_file", nargs="?")
    args = parser.parse_args()
    if args.request_file:
        try:
            requests = _read_requests(args.request_file)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        for index, request in enumerate(requests, 1):
            print(f"\nCASE {index}/{len(requests)}", flush=True)
            try:
                papers = request.get("papers", [])
                supplied = request.get("top_papers")
                if supplied is None and papers and all(isinstance(p, dict) and (p.get("paper_text") or p.get("abstract") or p.get("content")) for p in papers):
                    supplied = papers
                agent = LitScout()
                print(agent.batch_research(request["question"], papers, supplied), flush=True)
            except Exception as error:
                print(f"Case {index} failed: {error}", flush=True)
        return
    agent = LitScout()
    print("LitScout | Type quit to exit or reset to clear history.", flush=True)
    while True:
        try:
            question = input("\nYou: ").strip()
            if question.lower() in {"quit", "exit"}:
                break
            if question.lower() == "reset":
                agent = LitScout()
            elif question:
                print(agent.chat(question), flush=True)
        except (EOFError, KeyboardInterrupt):
            break
        except Exception as error:
            print(f"Error: {error}")

if __name__ == "__main__":
    main()
