"""LitScout entry point: interactive native tool calls and JSON batch reports."""
import argparse
import json
import re

from llm.paper_comparison import compare_papers, comparison_hint, is_comparison_request, selected_ranks


# Native tool calling for interactive conversation; deterministic reports for batch.

MODEL = "llama3.2"

# Context window: the most tokens the model can read and write in one call (Ollama's num_ctx).
# llama3.2 allows up to 131,072. A call that sets no num_ctx gets Ollama's default, which is
# 4,096 on a computer with less than 24 GiB of video memory. ARCHITECTURE.md has the details.
ANSWER_NUM_CTX = 16384       # answer_from_memory: the question, the chosen papers, earlier messages
CONTEXT_ALMOST_FULL = 0.8    # warn when a call used this share of its window
CONTEXT_FULL = 0.9           # after Ollama cuts old messages, the prompt still fills about 95% of the window


def context_usage(response, limit, label):
    """How much of the context window one model call used.

    Ollama returns two counts with every reply: prompt_eval_count (tokens the model read)
    and eval_count (tokens it wrote). limit is the num_ctx the call was made with.
    """
    read = response.get("prompt_eval_count") or 0
    written = response.get("eval_count") or 0
    return {"label": label, "read": read, "written": written, "used": read + written, "limit": limit}


def context_warning(usage):
    """What to tell the user about the context window: (level, text).

    level is "full", "almost", or "" (no warning). Ollama gives no error when a
    conversation is too long: it cuts the oldest messages and answers anyway. The only
    sign is the token count, so the warning is worked out from it.
    """
    if not usage or not usage.get("limit"):
        return "", ""
    if usage["used"] >= usage["limit"] or usage["read"] >= CONTEXT_FULL * usage["limit"]:
        return "full", ("The context window is full. The oldest messages are being cut off, so LitScout "
                        "no longer sees the start of this conversation. Please start a new conversation.")
    if usage["used"] >= CONTEXT_ALMOST_FULL * usage["limit"]:
        return "almost", ("The context window is almost full. When it is full, the oldest messages are "
                          "cut off and LitScout forgets them. Please start a new conversation soon.")
    return "", ""


# The two tools the model can call. The model picks the function and writes its arguments;
# LitScout checks the call (plan_tool_call) and then runs it (run_tool_call).
#   research:   a question or a topic -> a ranked list of papers
#   find_paper: one paper's title, arXiv link, arXiv ID, or DOI -> that one paper
TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "research",
        "description": "Search arXiv for papers on a research question or a topic, and rank the best ones. Use this when the user asks a question or names a topic.",
        "parameters": {"type": "object", "properties": {
            "question": {"type": "string", "description": "The user's message, copied word for word, with only filler words (umm, uh, like, you know) removed."}},
            "required": ["question"]}
    }},
    {"type": "function", "function": {
        "name": "find_paper",
        "description": "Look up one specific paper on arXiv. Use this only when the user gives the title of a paper, an arXiv link, an arXiv ID, or a DOI.",
        "parameters": {"type": "object", "properties": {
            "reference": {"type": "string", "description": "The paper's title, arXiv link, arXiv ID, or DOI, copied from the user's message."}},
            "required": ["reference"]}
    }},
]
TOOL_PROMPT = """You are LitScout, an assistant that finds academic papers on arXiv.
Call exactly one tool, once.
- Call find_paper when the user gives one specific paper: its title, an arXiv link, an arXiv ID, or a DOI. Copy that title, link, ID, or DOI as the reference.
- Call research when the user asks a question or names a topic. For the question, copy the user's message word for word. Remove only filler words such as umm, uh, like, and you know. Do not shorten it, reword it, or add anything.
Do not answer the question yourself."""

# When the question in the model's tool call cannot be used, the model is asked once more, in a
# plain request, only to clean the question (_model_cleaned_question).
CLEAN_QUESTION_PROMPT = """You clean up a question that someone said out loud.
Rewrite the question without its filler words: um, umm, uh, hmm, like, you know, I mean, so, okay, well.
Keep every other word exactly as it is, in the same order. Do not shorten the question, do not add words, and do not answer it.
Reply with the cleaned question only."""

# Filler words and phrases of spoken questions. The model may remove these from the user's
# message, and nothing else (see _is_faithful_copy).
FILLER_WORDS = frozenset("um umm uh uhh er hm hmm ah oh like so well okay ok actually basically really just yeah".split())
FILLER_PHRASES = ("you know", "i mean", "kind of", "sort of")
# Hesitation sounds are removed from a question wherever they are. The other filler words
# are removed only where they are set off from the sentence (see _without_fillers).
HESITATION_WORDS = frozenset("um umm uh uhh er erm hm hmm ah oh".split())
# A filler word right before one of these opens a question: "so how do ...", "well can ...".
QUESTION_STARTS = frozenset("how what why when where which who can could is are do does did will would should".split())

# Words that cannot name a research subject on their own: function words, filler words,
# the words people use to ask for papers ("find me five more papers"), everyday words of
# greetings and small talk ("good afternoon", "how does this work"), and words about the
# user's own task or about papers in general ("my literature review", "the abstract").
# A message made only of these words names no topic. See _search_text and classify_intent.
NOT_SUBJECT_WORDS = FILLER_WORDS | frozenset("""
a an the and or but nor so yet if of in on at to by for from with into onto about over under between among
is am are was were be been being do does did doing done has have had having
can could should would will shall may might must
not no don doesn didn isn aren wasn weren won wouldn shouldn couldn haven hasn hadn
i me my we us our you your he him his she her it its they them their this that these those there here
what which who whom whose when where why how also than then too very just any all each every both either one out off up
find search look looking show give get recommend suggest provide want need know tell help please go
paper papers essay essays article articles study studies literature publication publications research
topic subject more some new another other few several again change switch
hi hey hello kind sort stuff thing things whatever
thanks thank great nice cool awesome now heard guess mean
two three four five six seven eight nine ten
topics subjects question questions ask asking answer something anything everything nothing
good morning afternoon evening night day today tonight bye goodbye see later soon meet welcome sorry
yes yeah yep yup nope sure alright lol haha wow oops cheers thx ty pls plz perfect sounds fine yo sup hiya howdy
work works use using made built created name real able doing going feeling exactly vs versus
test testing let lets start started ready think interesting
whats hows thats wheres whos im ive dont cant doesnt isnt arent didnt youre theyre wasnt werent couldnt shouldnt wouldnt havent hasnt
review reviews thesis dissertation project assignment homework class course report presentation bibliography lit term semester exam
professor teacher advisor read reading whole abstract abstracts title titles author authors link links pdf summary summaries
citation citations cite reference references source sources
""".split())
# A text that starts with one of these words is a question or a request, not a paper's title.
NOT_TITLE_STARTS = FILLER_WORDS | frozenset("""
how what why when where which who whom whose can could does do did is are was were should would will
tell explain describe find search show give recommend suggest get look i i'm im my we please papers paper
hi hello hey thanks thank great
""".split())

# A DOI, with or without "https://doi.org/" in front.
DOI_PATTERN = r"(?:https?://(?:dx\.)?doi\.org/)?10\.\d{4,9}/\S+"

# ---- Patterns for classify_intent and is_small_talk. Each is matched against the message in lowercase.

# Greetings, thanks, and short reactions. The whole message must be made of these: "hi", "cool, thanks", "ok great".
SMALL_TALK_WORD = (r"(?:thank(?:s| you)(?: so much| very much| a lot)?(?:[, ]+i (?:really )?appreciate (?:it|that))?|many thanks|thx"
                   r"|(?:hi|hello|hey)(?: there)?|good (?:morning|afternoon|evening|night)|bye|goodbye|ok(?:ay)?|great|awesome|perfect"
                   r"|got it|understood|nice|cool|sounds good|i see|(?:that )?makes sense|no worries)")
SMALL_TALK_PATTERN = rf"{SMALL_TALK_WORD}(?:[,.!\s]+{SMALL_TALK_WORD})*[.!?\s]*"
# A question about LitScout itself: "who are you?", "what can you do?", "how are you?".
# It counts as small talk only when the message names no research subject.
ABOUT_LITSCOUT_PATTERN = (r"\b(?:who|what)\s+(?:are|r)\s+(?:you|u)\b|\bwhat\s+(?:can|do|could)\s+(?:you|u)\s+do\b"
                          r"|\bwho\s+(?:made|built|created|trained|developed)\s+(?:you|u)\b|\byour\s+name\b|\bhow\s+(?:are|r)\s+(?:you|u)\b")
# "are you a bot?", "are you an AI?", "are you a real person?" The whole message must match.
ARE_YOU_PATTERN = r"(?:so\s+)?are\s+(?:you|u)\s+(?:an?\s+)?(?:real\s+)?(?:bot|robot|ai|human|person|machine|program|computer|chatbot|chatgpt|llm|model|there)[.!?\s]*"

PAPERS_NOUN = r"(?:papers|essays|articles|studies|publications|literature|preprints)"
ONE_PAPER = r"(?:a|an|one|another)\s+(?:paper|essay|article|study)"
# Words that may stand between the verb and the noun: "find me five more papers", "get the latest review articles".
# "the" counts only before "latest", "best", and so on: "find the papers" asks about the papers on screen.
BETWEEN_WORDS = (r"(?:me|us|up|out|some|more|other|new|newer|another|additional|similar|recent|good|relevant|related|any|all|few|couple|several"
                 r"|a|of|the\s+(?:latest|newest|best|top|most|key|main|important|recent)|latest|newest|best|top|most|key|important|interesting"
                 r"|\d+|one|two|three|four|five|six|seven|eight|nine|ten|academic|scientific|research|review|survey|peer-reviewed|arxiv)")
# "I want to change my research topic", "let's switch topics", "new topic: ..."
CHANGE_TOPIC_PATTERN = (r"\b(?:change|changing|switch|switching|move|moving)\b.{0,40}\b(?:topics?|subjects?)\b"
                        r"|\b(?:new|different|another|next)\s+(?:research\s+)?(?:topic|subject)\b")
# "find me some papers", "search for studies on ...", "looking for recent papers", "get me an article"
FIND_PAPERS_PATTERN = rf"\b(?:find|search(?:\s+for)?|look(?:ing)?\s+for|look\s+up|retrieve|fetch|get\s+(?:me|us))\s+(?:{BETWEEN_WORDS}\s+){{0,6}}(?:{PAPERS_NOUN}|{ONE_PAPER})\b"
# The message starts with a request to search: "search for quantum annealing", "ok, now look up graph neural networks".
# Not "can you look up whether ...", which asks about something already said.
OPENING_WORDS = r"(?:ok(?:ay)?|great|thanks|thank\s+you|cool|nice|now|so|and|also|then|please)"
SEARCH_FIRST_PATTERN = (rf"^\W*(?:(?:{OPENING_WORDS}|can\s+you|could\s+you|would\s+you|will\s+you)\b\W*)*(?:search\s+(?:arxiv\s+)?for|look\s+up)\b"
                        r"(?!\s+(?:whether|if|how|what|when|where|who|why)\b)"
                        rf"|^\W*(?:{OPENING_WORDS}\b\W*)*search\b")
# "more papers", "any other studies", "show me different ones", "anything newer?".
# Not "the other papers": those are the ones on screen.
MORE_PAPERS_PATTERN = (rf"(?<!\bthe\s)\b(?:more|other|different|additional|newer|similar|easier|simpler)\s+(?:{PAPERS_NOUN}|ones)\b"
                       r"|\b(?:anything|something)\s+(?:newer|more\s+recent|easier|simpler|different|similar)\b")
# "papers about ...", "literature on ...", "research on ...", "a paper on ..."
PAPERS_ON_PATTERN = (rf"\b(?:{PAPERS_NOUN}|research)\s+(?:about|on|regarding|concerning|related\s+to|covering|dealing\s+with)\b"
                     rf"|\b{ONE_PAPER}\s+(?:about|on|regarding)\b")
# "don't search", "without searching"
NO_SEARCH_PATTERN = r"\b(?:do\s+not|don['’]?t|without|no\s+need\s+to|stop)\s+(?:find|search|retriev|look)"
# A paper named by its rank: "paper 2", "the second paper", "the last article"
RANK_PATTERN = r"\b(?:essay|paper|article|study)\s*#?\s*\d+\b|\b(?:first|second|third|fourth|fifth|last)\s+(?:essay|paper|article|study)\b"
# A paper named by its number alone: "number 2", "#3". Checked only when papers are on screen.
NUMBER_PATTERN = r"(?:\bnumber\s*|\bno\.\s*|#)[1-9]\b"
# Words that can point at LitScout itself. Only a message with one of them is checked with ABOUT_LITSCOUT_PROMPT.
# Before the first search, "this" and "here" can only mean LitScout. After a search they usually mean the papers.
LITSCOUT_WORDS_PATTERN = (r"\b(?:you|your|yours|u|ur|litscout|arxiv|keywords?|account|search|searches|searching"
                          r"|(?:do|can|could|should|must|may)\s+i|how\s+do\s+i)\b")
THIS_HERE_PATTERN = r"\b(?:this|here)\b"
# Words that point at the papers on screen or at an earlier answer:
# "these papers", "which one", "the authors", "any of them", "that approach", "you said"
PAPER_WORDS = r"(?:papers?|essays?|articles?|studies|authors?|abstracts?|titles?|links?)"
POINTS_AT_PAPERS_PATTERN = (
    rf"\b(?:these|those|both|all|each|every|which|whose)\s+(?:\w+\s+){{0,2}}?(?:{PAPER_WORDS}|ones?)\b"
    rf"|\bthe\s+(?:(?:first|second|third|fourth|fifth|last|other|same|two|three|four|five|listed|above|ranked|recommended)\s+)?(?:{PAPER_WORDS}|list|ranking)\b(?!\s+(?:about|on|regarding)\b)"
    r"|\b(?:this|that)\s+(?:paper|essay|article|study|one|list|ranking|answer|explanation|summary|research|work|approach|method|technique|result|finding|claim|idea|topic|field|area)\b"
    r"|\b(?:first|second|third|fourth|fifth|last|other)\s+(?:one|two|three)\b"
    r"|\bof\s+(?:them|these|those)\b|\b(?:rank|sort|order|list|group)\s+them\b"
    r"|\byou\s+(?:just\s+)?(?:said|mentioned|showed|listed|found|recommended|gave|wrote|meant?)\b"
    r"|\byour\s+(?:last\s+|previous\s+)?(?:answer|explanation|summary|list|ranking|recommendations?|reply|response)\b")

# ---- The three prompts that classify_intent can send. None is sent when a pattern above decides.
# ABOUT_LITSCOUT_PROMPT: before a search starts on a message that did not ask for papers in so many
# words, and that has a word such as "you" or "search": is the message about LitScout itself?
# SAME_TOPIC_PROMPT and SUBJECT_PROMPT: after a search, for a message that no pattern decides.

ABOUT_LITSCOUT_PROMPT = """You read one message that a student typed into LitScout, a program that searches arXiv for academic papers.
Decide what the message is about. Answer with exactly one word: TOOL or TOPIC.

TOOL: the message is about LitScout itself or about using it: what it is, who made it, what it can do, which fields or sources it covers, how it finds, picks, or ranks papers, how new its papers are, how to type a question, how long a search takes, whether it is free, what it remembers. A remark that asks for nothing is also TOOL.
TOPIC: the message asks about a subject that papers could be written about, or asks LitScout to explain, find, or tell something about such a subject.

Examples:
"which subjects do you cover?" -> TOOL
"do you only cover physics, or chemistry and medicine too?" -> TOOL
"how long does one search take?" -> TOOL
"do I have to type keywords?" -> TOOL
"is this free?" -> TOOL
"where do you get the papers from?" -> TOOL
"how do you pick the papers?" -> TOOL
"how new are the papers you find?" -> TOOL
"what kind of questions can I ask you?" -> TOOL
"can you search other websites too?" -> TOOL
"are you a robot?" -> TOOL
"my friend said I should try this" -> TOOL
"can you explain how vaccines work?" -> TOPIC
"how do you train a neural network with little data?" -> TOPIC
"what do you know about black holes?" -> TOPIC
"how do I measure the accuracy of a classifier?" -> TOPIC
"can I use solar panels in cloudy places?" -> TOPIC
"I need to learn about game theory" -> TOPIC

Answer only TOOL or TOPIC."""

# First question: is the message about the current topic, about a new subject, or small talk?
SAME_TOPIC_PROMPT = """You sort one message from a student who is using LitScout, an assistant that finds academic papers.
LitScout has already found papers on the current topic. Answer with exactly one word: SAME, NEW, or CHAT.

SAME: the message is about the current topic or about the papers found. This includes short questions that only make sense after the earlier answers, such as "why is that important?" or "can you explain that more simply?".
NEW: the message asks about a subject that is different from the current topic.
CHAT: a greeting, thanks, a reaction such as "ok great" or "that makes sense", or a question about the assistant.

A message that names no subject of its own is SAME. It is NEW only when it names a different subject.

Examples, when the current topic is "how do bees find flowers":
"what are the main limitations?" -> SAME
"is this practical yet?" -> SAME
"what does that mean?" -> SAME
"which approach works best?" -> SAME
"how do bees see color?" -> SAME
"how do volcanoes erupt?" -> NEW
"tell me about deep learning for speech" -> NEW
"my teacher wants me to study black holes" -> NEW
"that makes sense" -> CHAT
"perfect, thanks" -> CHAT

Do not answer the message itself. Answer only SAME, NEW, or CHAT."""

# Second question, asked only after the answer NEW: which subject does the message name?
SUBJECT_PROMPT = """You read one message from a student who is talking with an assistant that finds academic papers.
Write the research subject that the message itself names, in a few words copied from the message.
If the message names no subject of its own, write NONE. A message names no subject when it only points at something said earlier (it, that, this, they, the papers) or asks a general question such as "what are the limitations?", or when it is a greeting, thanks, or a reaction.

Examples:
"how do volcanoes erupt?" -> volcanoes erupt
"tell me about deep learning for speech" -> deep learning for speech
"my teacher wants me to study black holes" -> black holes
"can dogs smell cancer?" -> dogs smell cancer
"is solar power cheaper than coal?" -> solar power and coal
"what are the main limitations?" -> NONE
"is this practical yet?" -> NONE
"what does that mean?" -> NONE
"which approach works best?" -> NONE
"ok great" -> NONE

Write only the subject or NONE."""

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
    global parse_arxiv_id, fetch_paper, search_by_title, same_key
    import ollama
    from research_pipeline import (run, format_report, _read_requests, TOP_N, AUDIENCE, grade_papers, extract, summarize, explain, add_topic_overview)
    from llm.arxiv_api import parse_arxiv_id, fetch_paper, search_by_title
    from llm.verifier import same_key


def format_lookup(report, markdown=False):
    """The reply for a one-paper lookup: the paper, or why it was not found.

    A lookup has one paper at most, so there is no overview across papers and no offer
    to compare. markdown=True gives the web page's layout; the default is plain text.
    """
    lookup = report.get("lookup") or {}
    papers = report.get("ranking") or []
    label = (lambda text: f"**{text}**") if markdown else (lambda text: text)
    blocks = []
    if not papers:
        blocks.append(lookup.get("message") or "The paper could not be found on arXiv.")
        if lookup.get("closest"):
            blocks.append("\n".join([label("The closest titles on arXiv are:")]
                                    + [f"- {paper['title']} ({paper['link']})" for paper in lookup["closest"]]))
            blocks.append("To look one of them up, send its link.")
    else:
        paper = papers[0]
        blocks.append(f"{label('Found on arXiv:')} {paper.get('title', 'Untitled paper')}")
        blocks.append(str(paper.get("link", "")))
        if paper.get("explanation"):
            blocks.append(f"{label('In plain English:')} {paper['explanation']}")
        if paper.get("quote"):
            blocks.append(f"{label('From the abstract:')} \"{paper['quote']}\"")
        if paper.get("summary"):
            blocks.append(f"{label('Summary:')}\n{paper['summary']}")
        details = paper.get("details")
        if isinstance(details, dict):
            lines = [label("Key details:")]
            for key in ("task", "data", "method", "results"):
                item = details.get(key)
                if isinstance(item, dict) and item.get("value"):
                    lines.append(f"- {key.capitalize()}: {item['value']}" + (f' Evidence: "{item["quote"]}"' if item.get("quote") else ""))
            blocks.append("\n".join(lines))
    if report.get("warnings"):
        blocks.append("\n".join([label("Warnings:")] + ["- " + warning for warning in report["warnings"]]))
    if markdown:
        return "\n\n".join(blocks)
    return "\n".join(["LitScout", "", f"You asked: {report.get('original_question', '')}", ""] + blocks)


def report_text(report):
    """The text of a report: a one-paper lookup or a ranked search."""
    return format_lookup(report) if report.get("kind") == "paper_lookup" else format_report(report)


class LitScout:
    def __init__(self):
        load_dependencies()
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.tools = {"research": self.research, "find_paper": self.find_paper}
        self.latest_report = None
        self.research_history = []
        self.last_research_question = ""
        self.last_tool_call = None
        self.last_context = None  # context_usage() of the last answer; the web page shows it

    def research(self, question: str) -> dict:
        return run(question)

    def find_paper(self, reference: str) -> dict:
        """Look up one paper on arXiv by its DOI, link, arXiv ID, or exact title.

        Returns a report with that one paper, or with no paper and the reason. Nothing is
        searched or ranked, so the report has no overview and nothing to compare.
        """
        reference = str(reference).strip()
        paper, closest, warnings = None, [], []
        status, message = "not_found", ""
        try:
            doi = re.sub(r"^doi:\s*", "", reference, flags=re.I)
            arxiv_id = parse_arxiv_id(doi)
            if arxiv_id:
                paper = fetch_paper(arxiv_id)
                message = "No paper exists on arXiv with this DOI, link, or ID."
            elif re.fullmatch(DOI_PATTERN, doi, re.I):
                message = "This is not an arXiv DOI, so the paper cannot be looked up on arXiv."
            else:
                # A title must match arXiv's title exactly; capitals, accents, punctuation and spaces do not count.
                found = search_by_title(reference, max_results=25)
                paper = next((item for item in found if same_key(item["title"]) == same_key(reference)), None)
                closest = [] if paper else found[:3]
                message = "No arXiv paper has exactly this title."
        except (ConnectionError, ValueError) as error:
            status, message = "unchecked", f"arXiv could not be asked, so the paper could not be looked up. {error}"
        if paper:
            status, message = "found", ""
            paper = dict(paper, source="user", rank=1, reason="You asked for this paper.")
            for key, function in (("details", extract), ("summary", summarize)):
                try:
                    paper[key] = function(paper["paper_text"])
                except Exception as error:
                    warnings.append(f"{key.capitalize()} failed ({error}).")
            try:
                paper.update(explain(paper["paper_text"], AUDIENCE))
            except Exception as error:
                warnings.append(f"Explanation failed ({error}).")
        return {"kind": "paper_lookup", "original_question": reference, "clarified_question": reference,
                "is_clear": True, "note": "", "queries": [], "citation_checks": [],
                "ranking": [paper] if paper else [], "warnings": warnings, "topic_overview": None,
                "lookup": {"reference": reference, "status": status, "message": message,
                           "closest": [{"title": item["title"], "link": item["link"]} for item in closest]}}

    def remember_report(self, report):
        self.latest_report = report
        self.research_history.append(report)
        # A report made through a tool call also records the question the tool searched for.
        self.last_research_question = report.get("search_question") or report.get("original_question", "")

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
        response = ollama.chat(model=MODEL, messages=[{"role":"system", "content":prompt}, *history, {"role":"user", "content":json.dumps(context, ensure_ascii=False, default=str)}], options={"temperature":0,"num_ctx":ANSWER_NUM_CTX})
        self.last_context = context_usage(response, ANSWER_NUM_CTX, "answer from the papers")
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
        output = report_text(report)
        # Comparing is offered only for a ranked list of two or more papers, never for a one-paper lookup.
        hint = comparison_hint(len(report.get("ranking", []))) if offer_comparison and report.get("kind") != "paper_lookup" else ""
        return self._reply(f"{output}\n\n{hint}" if hint else output)

    def classify_intent(self, question):
        """Which way one message goes: NEW_RESEARCH, FOLLOW_UP, or GENERAL_CHAT.

        The first rule that matches decides. Rules 1 to 4 and 6 to 8 are patterns and
        ask the model nothing. Rule 5 asks the model only about a message that has a
        word such as "you" or "search". Rule 9 is the model step.
        """
        q = question.strip().lower()
        papers = (self.latest_report or {}).get("ranking") or []
        may_search = not re.search(NO_SEARCH_PATTERN, q)
        # 1. The message asks for a search in so many words: "find me papers ...", "change my topic to ...".
        if may_search and (re.search(CHANGE_TOPIC_PATTERN, q) or re.search(FIND_PAPERS_PATTERN, q)):
            return "NEW_RESEARCH"
        # 2. It names a paper by rank: "paper 2", "the second paper". With papers on screen, also "number 2".
        if self.requested_ranks(question) or re.search(RANK_PATTERN, q) or (papers and re.search(NUMBER_PATTERN, q)):
            return "FOLLOW_UP"
        # 3. It asks for more papers or other papers.
        if may_search and re.search(MORE_PAPERS_PATTERN, q):
            return "NEW_RESEARCH"
        # 4. A greeting, thanks, or a question such as "who are you?".
        if self.is_small_talk(question):
            return "GENERAL_CHAT"
        # 5. No papers yet, so there is nothing to follow up on. A message that names a subject
        #    is a search, unless it is about LitScout itself ("how long does a search take?").
        if not papers:
            if not may_search or not self._subject_words(question) or self._about_litscout(question):
                return "GENERAL_CHAT"
            return "NEW_RESEARCH"
        # 6. "don't search": answer from the papers on screen.
        if not may_search:
            return "FOLLOW_UP"
        # 7. It points at the papers on screen or at an earlier answer: "these papers", "which one", "you said".
        if re.search(POINTS_AT_PAPERS_PATTERN, q):
            return "FOLLOW_UP"
        # 8. It starts with a request to search, or has "papers about ...", "literature on ...".
        if re.search(SEARCH_FIRST_PATTERN, q) or re.search(PAPERS_ON_PATTERN, q):
            return "NEW_RESEARCH"
        # 9. A message with none of these signs: the current topic, or a new one?
        return self._same_topic_or_new(question)

    @staticmethod
    def _without_fillers(text):
        """A spoken question without its filler words. Nothing else is changed.

        "so, uh, how can phones, like, train a model without, um, sharing data?" becomes
        "how can phones train a model without sharing data?".

        - A hesitation sound ("um", "uh", "hmm") is removed wherever it is.
        - Another filler ("like", "so", "you know", "actually") is removed only where it is
          set off from the sentence: by commas on both sides, or in the run of fillers that
          opens the message. So "apps like Netflix" and "do you know" keep their words.
        """
        tokens = str(text).split()

        def core(token):
            return re.sub(r"(.)\1{2,}", r"\1\1", token.strip(",.!?;:").lower())  # "ummm" counts as "umm"

        def filler_at(i):
            """The filler at position i as (word, width), or (None, 1). "you know" is two tokens wide."""
            if i + 1 < len(tokens) and tokens[i].isalpha() and f"{core(tokens[i])} {core(tokens[i + 1])}" in FILLER_PHRASES:
                return f"{core(tokens[i])} {core(tokens[i + 1])}", 2
            word = core(tokens[i])
            return (word, 1) if word in FILLER_WORDS or word in HESITATION_WORDS else (None, 1)

        kept, removed_before, i = [], False, 0
        while i < len(tokens):
            word, width = filler_at(i)
            last, after = tokens[i + width - 1], i + width
            if word is None:
                remove = False
            elif word in HESITATION_WORDS:
                remove = True
            elif not kept:  # the run of fillers that opens the message: "umm so like, how ..."
                next_is_filler = after < len(tokens) and filler_at(after)[0] is not None
                next_opens_question = after < len(tokens) and core(tokens[after]) in QUESTION_STARTS
                remove = last.endswith(",") or next_is_filler or next_opens_question
            else:           # inside the sentence: only a filler that is set off on both sides
                set_off_before = kept[-1].endswith(",") or removed_before
                set_off_after = last[-1] in ",.!?" or after == len(tokens)
                remove = set_off_before and set_off_after
            if remove:
                if kept:
                    kept[-1] = kept[-1].rstrip(",")  # the comma belonged to the filler
                    if last[-1] in ".!?" and kept[-1][-1] not in ".!?":
                        kept[-1] += last[-1]  # "is it, like?" keeps its question mark
            else:
                kept.extend(tokens[i:after])
            removed_before = remove
            i = after
        return " ".join(kept)

    @staticmethod
    def _stem(word):
        """A word without its ending, so "errors" and "error", or "predicting" and "prediction", count as one word."""
        for ending in ("ations", "ation", "ings", "ing", "ions", "ion", "ers", "er", "ed", "es", "s", "e"):
            if word.endswith(ending) and len(word) - len(ending) >= 4:
                return word[:-len(ending)]
        return word

    def _new_subject_words(self, text):
        """The words of a text that can name a subject and that the papers on screen do not use."""
        report = self.latest_report or {}
        parts = [self.last_research_question, report.get("original_question", ""), report.get("clarified_question", "")]
        for paper in report.get("ranking") or []:
            parts += [paper.get(key) or "" for key in ("title", "paper_text", "abstract", "summary", "explanation")]
        seen = {self._stem(word) for word in re.findall(r"[a-z0-9]+", " ".join(map(str, parts)).lower())}
        words = re.findall(r"[a-z0-9]+", re.sub(r"['’][a-z]*", "", str(text).lower()))  # "people's" -> "people"
        return [word for word in words if len(word) > 1 and not word.isdigit()
                and word not in NOT_SUBJECT_WORDS and self._stem(word) not in seen]

    @staticmethod
    def _short_answer(system, user, limit):
        """One short ollama.chat() answer, or "" when Ollama cannot be reached."""
        try:
            response = ollama.chat(model=MODEL, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                   options={"temperature": 0, "num_predict": limit})
            return response["message"]["content"].strip()
        except Exception:
            return ""

    def _about_litscout(self, question):
        """True when the model says a message is about LitScout itself, not about a research subject.

        Asked before a search starts on a message that did not ask for papers in so many
        words. The model is asked only when the message has a word that can point at
        LitScout ("you", "search", "arxiv"; before the first search also "this" and "here").
        Every other message is taken as a research subject, with no model call.
        """
        clean = self._without_fillers(question).lower()
        papers = (self.latest_report or {}).get("ranking") or []
        if not (re.search(LITSCOUT_WORDS_PATTERN, clean) or (not papers and re.search(THIS_HERE_PATTERN, clean))):
            return False
        return "TOOL" in self._short_answer(ABOUT_LITSCOUT_PROMPT, f'"{self._without_fillers(question)}" ->', 8).upper()

    def _same_topic_or_new(self, question):
        """Rule 9 of classify_intent: the model step, for a message that no pattern decides.

        A wrong new search costs minutes and replaces the papers on screen. So a search
        starts only when every check agrees: the model says the message is about a
        different subject, the message is not about LitScout itself, the model can name
        the subject, and the papers on screen do not use the subject's words. In every
        other case the message is answered from the papers (FOLLOW_UP), or it is small
        talk (GENERAL_CHAT).
        """
        clean = self._without_fillers(question)
        titles = [f"{rank}. {paper.get('title', '')}" for rank, paper in enumerate((self.latest_report or {}).get("ranking") or [], 1)]
        context = "\n".join([f"Current topic: {self.last_research_question}", "Papers found:", *titles, "", f"Message: {clean}"])
        answer = re.search(r"SAME|NEW|CHAT", self._short_answer(SAME_TOPIC_PROMPT, context, 8).upper())
        answer = answer.group(0) if answer else "SAME"
        if answer == "CHAT":
            return "GENERAL_CHAT"
        if answer == "NEW":
            if self._about_litscout(question):
                return "GENERAL_CHAT"
            subject = self._short_answer(SUBJECT_PROMPT, f'"{clean}" ->', 24)
            if subject and not re.fullmatch(r"\W*none\W*", subject, re.I) and self._new_subject_words(subject):
                return "NEW_RESEARCH"
        return "FOLLOW_UP"

    def needs_research(self, question):
        return self.classify_intent(question) == "NEW_RESEARCH"

    def chat(self, question: str) -> str:
        if is_comparison_request(question):
            return self.compare_recommendations(question)
        # A DOI, an arXiv link, or "the paper <title>" is a request to look that paper up.
        intent = "NEW_RESEARCH" if self._named_paper(question) else self.classify_intent(question)
        self.messages.append({"role":"user","content":question})
        if intent != "NEW_RESEARCH":
            return self.answer_from_memory(question, intent)
        # A new search goes through a tool call: the model calls research or find_paper,
        # LitScout checks the call and runs it once. The report then goes straight to
        # the user, so the model never rewrites the list of papers.
        call = self.plan_tool_call(question)
        if call is None:
            return self._reply("What research topic would you like me to search for?")
        print(f"[LitScout] Tool call: {call['text']}" + (f" ({call['note']})" if call["note"] else ""), flush=True)
        previous = self.latest_report
        self.latest_report = None
        report = self.run_tool_call(call)
        if report.get("kind") == "paper_lookup" and not report.get("ranking"):
            self.latest_report = previous  # nothing was found, so the earlier papers stay available
            return self._reply(report_text(report))
        return self._finish_research(report, offer_comparison=True)

    # ---- Tool calling -------------------------------------------------------------
    # plan_tool_call: the model picks the tool and writes its arguments; LitScout checks them.
    # run_tool_call:  LitScout runs the tool once, through the self.tools list.

    @staticmethod
    def _subject_words(text):
        """The words of a text that can name a research subject, cut to 5 letters so "errors" matches "error"."""
        text = re.sub(r"['’][a-z]*", "", str(text).lower())  # "don't" -> "don", "people's" -> "people"
        text = re.sub(r"([a-z])\1{2,}", r"\1", text)  # "heyyy" -> "hey", "sooo" -> "so"
        words = re.findall(r"[a-z0-9][a-z0-9-]+", text)
        return {word[:5] for word in words if word not in NOT_SUBJECT_WORDS and not word.isdigit()}

    @staticmethod
    def _plain_words(text):
        """The words of a text without filler words, for comparing two versions of a question."""
        text = str(text).lower()
        for phrase in FILLER_PHRASES:
            text = re.sub(rf"\b{phrase}\b", " ", text)
        words = re.findall(r"[a-z0-9]+(?:['’-][a-z0-9]+)*", text)
        return {word for word in words if word not in FILLER_WORDS}

    def _is_faithful_copy(self, candidate, source):
        """True when the model's question is the user's text with only filler words removed.

        The model may not shorten, reword, or add to what the user asked. A shortened
        question changes what gets searched: "prevent heart attack" was cleaned into
        "What is the cause of a heart attack?".
        """
        if not isinstance(candidate, str) or not candidate.strip():
            return False
        wanted = self._plain_words(source)
        return bool(wanted) and self._plain_words(candidate) == wanted

    def _search_text(self, question):
        """What to search for, in the user's own words.

        Returns (text, reused). When the message names no topic ("find me more papers"),
        the text is the last topic and reused is True. With no last topic, the text is None.
        The text is also None when the message asks to change topic and names no new one.
        """
        generic = re.fullmatch(r"(?:please\s+)?(?:find|search for|look for|recommend|show|give)(?:\s+me)?(?:\s+some|\s+more|\s+new)?\s+(?:papers|essays|articles|studies|literature)[.!?\s]*", question.lower().strip())
        text = question
        if not generic:
            # Cut "change my topic to" from the front and "find me some papers" from the end.
            text = re.sub(r"^.*?\b(?:change|switch)\s+(?:my\s+)?(?:research\s+)?topic\s+to\s+", "", text, flags=re.I)
            text = re.sub(r"[.!?\s]+(?:please\s+)?(?:find|show|give|recommend)\s+me\s+(?:some\s+)?(?:papers|essays|articles|studies)[.!?\s]*$", "", text, flags=re.I)
        if not generic and not self._subject_words(text) and re.search(CHANGE_TOPIC_PATTERN, question.lower()):
            return None, True  # "let's change the topic" names no new topic, so the old one is not searched again
        if generic or not self._subject_words(text):
            return (self.last_research_question or None), True
        return text, False

    def _model_tool_call(self, source):
        """Ask the model to call a tool for this text.

        Returns (name, arguments) for its first call to a tool in self.tools, or None
        when the model made no usable call or Ollama could not be reached.
        """
        try:
            response = ollama.chat(
                model=MODEL,
                messages=[{"role": "system", "content": TOOL_PROMPT}, {"role": "user", "content": source}],
                tools=TOOL_SCHEMAS,
                # A tool call needs few tokens. The cap stops a reply that never ends.
                options={"temperature": 0, "num_predict": 120},
            )
            for call in response["message"].get("tool_calls") or []:
                name, arguments = call["function"]["name"], call["function"]["arguments"]
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
                if name in self.tools and hasattr(arguments, "get"):
                    return name, dict(arguments)  # only the first call is used: one search per message
        except Exception:
            pass  # the search still runs, on the user's own words
        return None

    def _model_cleaned_question(self, source):
        """Ask the model, in a plain request, to rewrite a spoken question without its filler words.

        Returns its answer, or "" when Ollama cannot be reached. The caller checks the answer
        with _is_faithful_copy before using it.
        """
        return self._short_answer(CLEAN_QUESTION_PROMPT, source, 160).strip().strip('"“”').strip()

    @staticmethod
    def _named_paper(text):
        """The one paper a message names outright, or None.

        Returns an arXiv DOI, link, or ID found in the message, or another publisher's DOI.
        Failing that, a title given in double quotes, or after wording such as
        "find the paper ..." or "paper titled ...".
        """
        text = str(text).strip()
        for token in text.split():
            token = token.strip("()[]<>\"'“”‘’.,;!?")
            doi = re.sub(r"^doi:\s*", "", token, flags=re.I)
            if parse_arxiv_id(doi) or re.fullmatch(DOI_PATTERN, doi, re.I):
                return token
        quoted = re.search(r"[\"“]([^\"”]+)[\"”]", text)
        if quoted and len(quoted.group(1).split()) >= 2:
            # Quotes mark a title when the message is about a paper, or is little more than the quote.
            if re.search(r"\b(?:paper|article|titled?)\b", text, re.I) or len(quoted.group(1)) >= 0.8 * len(text):
                return quoted.group(1).strip()
        named = (re.search(r"\b(?:paper|article)\s+(?:titled|called|named|entitled)\s+(.+?)[.!?\s]*$", text, re.I)
                 or re.search(r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:find|show|get|fetch|open|look\s+up|search\s+for|pull\s+up|give)"
                              r"\s+(?:me\s+)?(?:the|this)\s+(?:paper|article)\s+(.+?)[.!?\s]*$", text, re.I))
        if named and not re.match(r"(?:about|on|that|which|by|from|where|with|for|of|in)\b", named.group(1), re.I):
            return named.group(1).strip("\"'“”‘’ ")
        return None

    @staticmethod
    def _could_be_title(text):
        """True when a text is not worded as a question or a request, so it may be a paper's title."""
        words = str(text).split()
        if not words or len(words) > 30 or str(text).rstrip().endswith("?"):
            return False
        return words[0].lower().strip(",.!:;") not in NOT_TITLE_STARTS

    @staticmethod
    def _exact_arxiv_title(text):
        """The arXiv paper whose title is exactly this text, or None.

        Capital letters, accents, punctuation and spaces do not count. None also when
        arXiv cannot be reached: the message is then searched as a topic.
        """
        try:
            wanted = same_key(text)
            return next((paper for paper in search_by_title(text, max_results=25)
                         if wanted and same_key(paper["title"]) == wanted), None)
        except (ConnectionError, ValueError):
            return None

    @staticmethod
    def is_small_talk(question):
        """True for a greeting, thanks, or a question about LitScout itself: a message that needs no papers."""
        q = re.sub(r"([a-z])\1{2,}", r"\1", str(question).strip().lower())  # "heyyy" -> "hey"
        if re.fullmatch(SMALL_TALK_PATTERN, q) or re.fullmatch(ARE_YOU_PATTERN, q):
            return True
        # "what can you do?" is small talk. "what can you do about overfitting?" names a subject, so it is not.
        return bool(re.search(ABOUT_LITSCOUT_PATTERN, q)) and not LitScout._subject_words(q)

    def asks_to_search(self, question):
        """True when a message asks for a new search: "find papers about ...", or a paper's DOI, link, or ID."""
        q = str(question).strip().lower()
        papers = r"(?:papers|essays|articles|studies|literature|publications)"
        if re.search(rf"\b(?:find|search|look\s+for|retrieve|recommend|suggest|show|give|provide)\b.{{0,100}}\b{papers}\s+(?:about|on|for|regarding|related\s+to)\b", q):
            return True
        named = self._named_paper(question)
        return bool(named and (parse_arxiv_id(re.sub(r"^doi:\s*", "", named, flags=re.I)) or re.fullmatch(DOI_PATTERN, named, re.I)))

    def plan_tool_call(self, question):
        """First step of a search: the model calls a tool, and LitScout checks the call.

        Returns the call to run, or None when the message names no topic and there is
        no earlier topic to reuse. The call is a dict:
            name             the function to run: "research" or "find_paper"
            arguments        what the function will be run with
            text             the call as one line to show the user: research(question="...")
            called_by_model  True when the model called this same function
            note             why the call is not exactly the model's own, or ""
            user_message     what the user typed
            reused_topic     True when the message named no topic and the last topic is searched again

        Which function runs is decided by what can be checked, not by the model alone:
        find_paper when the message names one paper outright (a DOI, a link, an ID, a quoted
        title), or when arXiv has a paper with exactly this title; research otherwise.
        """
        named = self._named_paper(question)
        source, reused = (question.strip(), False) if named else self._search_text(question)
        if source is None:
            return None
        proposed = self._model_tool_call(source)
        model_name, model_arguments = proposed if proposed else (None, {})

        # The last resort for the question: LitScout removes the filler words itself, and nothing else.
        cleaned = self._without_fillers(source) or source
        name, arguments, reason = "research", {"question": cleaned}, "the message is a question or a topic"
        if named:
            name, arguments, reason = "find_paper", {"reference": named}, "the message names one paper"
        elif not reused:
            # A bare title: ask arXiv whether a paper has exactly this title.
            candidates = []
            reference = model_arguments.get("reference") if model_name == "find_paper" else None
            if isinstance(reference, str) and reference.strip() and self._plain_words(reference) <= self._plain_words(source):
                candidates.append(reference.strip())
            if self._could_be_title(source) and len(source.split()) >= 4:
                candidates.append(source)
            for candidate in dict.fromkeys(candidates):
                if self._exact_arxiv_title(candidate):
                    name, arguments, reason = "find_paper", {"reference": candidate}, "arXiv has a paper with exactly this title"
                    break
            else:
                if candidates:
                    reason = "no arXiv paper has exactly that title"

        # The question to search is the user's own words without the filler words. The model
        # cleans it: in its tool call, or, when that version dropped or changed other words,
        # in a second, plain request. Each version is used only if it is a faithful copy.
        cleaned_by = "LitScout"
        if name == "research":
            candidate = model_arguments.get("question") if model_name == "research" else None
            if self._is_faithful_copy(candidate, source):
                arguments, cleaned_by = {"question": candidate.strip()}, "the tool call"
            elif cleaned != source:
                again = self._model_cleaned_question(source)
                if self._is_faithful_copy(again, source):
                    arguments, cleaned_by = {"question": again}, "a second request"
            # The model sometimes leaves a filler in ("how do chatbots, like, look up ..."),
            # so its version gets the same cleanup. This removes fillers and nothing else.
            arguments = {"question": self._without_fillers(arguments["question"]) or arguments["question"]}

        note = ""
        if model_name is None:
            note = "LitScout ran the tool itself, because the model did not call one."
        elif model_name != name:
            note = f"The model called {model_name}. LitScout used {name}, because {reason}."
        elif name == "research" and cleaned_by == "a second request":
            note = "The model cleaned the question in a second request, because its tool call changed other words."
        elif name == "research" and cleaned_by == "LitScout":
            if cleaned != source:
                note = "LitScout removed the filler words itself, because the model's versions changed other words too."
            else:
                note = "LitScout searched the user's own words, because the model's version changed them."
        text = f"{name}({', '.join(f'{key}={json.dumps(value, ensure_ascii=False)}' for key, value in arguments.items())})"
        self.last_tool_call = {"name": name, "arguments": arguments, "text": text, "called_by_model": model_name == name,
                               "note": note, "user_message": question, "reused_topic": reused}
        return self.last_tool_call

    def run_tool_call(self, call):
        """Second step of a search: run the planned tool once and return its report.

        The report goes straight to the user. It is not sent back to the model for a
        closing reply: when that was tried, llama3.2 answered with papers it made up.
        """
        report = self.tools[call["name"]](**call["arguments"])
        papers = report.get("ranking", [])
        if call["name"] == "research":
            report["search_question"] = call["arguments"]["question"]
        elif papers:
            report["search_question"] = papers[0].get("title", "")  # after a lookup, the paper's title is the topic
        report["tool_call"] = {key: call[key] for key in ("name", "arguments", "text", "called_by_model", "note")}
        if not call["reused_topic"]:
            report["original_question"] = call["user_message"].strip()  # "You asked:" shows what the user typed
        if call["called_by_model"]:
            # Keep the model's call and the tool's result in the conversation record.
            result = {"papers_found": len(papers), "searched_for": report.get("clarified_question", "")}
            self.messages.append({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": call["name"], "arguments": call["arguments"]}}]})
            self.messages.append({"role": "tool", "tool_name": call["name"], "content": json.dumps(result, ensure_ascii=False)})
        return report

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
                level, warning = context_warning(agent.last_context)
                if level:
                    print(f"\n[LitScout] {warning} Type reset to start one.", flush=True)
        except (EOFError, KeyboardInterrupt):
            break
        except Exception as error:
            print(f"Error: {error}")

if __name__ == "__main__":
    main()
