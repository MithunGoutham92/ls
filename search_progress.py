"""Follow one search, for a short display on the web page.

research_pipeline.run says what it is doing through progress(message). SearchProgress reads
those messages and keeps the few facts a user wants to see while waiting: which step is
running, the cleaned-up question, the keywords being searched, and how many papers were
screened and kept. This file has no Streamlit code, so it can be tested on its own.
"""

import ast
import re

TITLE_LENGTH = 70  # a longer paper title is cut, so the display stays on one line
MARKDOWN_MARKS = re.compile(r"([\\`*_\[\]~$])")  # characters that Markdown reads as formatting


def plain_text(text):
    """Text for a line of Markdown, shown exactly as it is.

    A paper title or a question can hold characters that Markdown reads as formatting:
    "2*3*4" would lose its stars, and "a $5 sensor or a $20 one" would turn into a formula.
    """
    return MARKDOWN_MARKS.sub(r"\\\1", str(text))


class SearchProgress:
    def __init__(self, wanted=5):
        self.wanted = wanted          # how many papers the search tries to find
        self.step = "Starting the search"
        self.question = ""            # the cleaned-up question that is searched
        self.keywords = []            # the keyword sets of the current search round
        self.all_keywords = []        # every keyword set so far, in the order it was used
        self.rounds = 0               # search rounds started
        self.screened = 0             # papers screened so far, over all rounds
        self.kept = 0                 # papers that fit so far
        self.now = ""                 # what is being worked on right now, such as the paper being screened

    def _use_keywords(self, keywords):
        self.keywords = [str(keyword).strip() for keyword in keywords if str(keyword).strip()]
        self.all_keywords += [keyword for keyword in self.keywords if keyword not in self.all_keywords]

    def update(self, message):
        """Take in one progress message from the search."""
        message = str(message).strip()

        def found(pattern):
            return re.match(pattern, message)

        if found(r"Step 1/8"):
            self.step = "Cleaning up the question"
        elif match := found(r"Clarification finished: (.+)"):
            self.question = match.group(1).strip()
        elif found(r"Step 2/8"):
            self.step = "Writing search keywords"
        elif match := found(r"Search queries ready: (.+)"):
            self._use_keywords(match.group(1).split("; "))
        elif found(r"Step 3/8: verifying"):
            self.step = "Checking the recommended papers"
        elif match := found(r"Recommended citation (\d+)/(\d+)"):
            self.now = f"Recommended paper {match.group(1)} of {match.group(2)}"
        elif found(r"Step 4/8"):
            self.step, self.now = "Searching arXiv", ""
        elif match := found(r"Search round (\d+)/(\d+)"):
            self.rounds = int(match.group(1))
            self.step, self.now = f"Searching arXiv, round {match.group(1)} of at most {match.group(2)}", ""
        elif match := found(r"Search queries: (\[.*\])"):
            try:
                keywords = ast.literal_eval(match.group(1))
            except (ValueError, SyntaxError):
                keywords = []
            if isinstance(keywords, list) and keywords:
                self._use_keywords(keywords)
        elif match := found(r"Found (\d+) candidate papers"):
            self.now = f"{match.group(1)} new papers to screen"
        elif found(r"No new papers found in this round"):
            self.now = "No new papers in this round"
        elif match := found(r"Screening (\d+)/(\d+): (.*)"):
            self.screened += 1
            title = " ".join(match.group(3).split())
            if len(title) > TITLE_LENGTH:
                title = title[:TITLE_LENGTH + 1].rsplit(" ", 1)[0].rstrip(" ,:;-") + "…"  # cut between two words
            self.now = f"Screening paper {match.group(1)} of {match.group(2)}: {title}"
        elif match := found(r"Included .*Total: (\d+)"):
            self.kept = int(match.group(1))
        elif found(r"Recovered "):
            self.kept += 1
        elif found(r"Generating fresh follow-up search queries"):
            self.now = "Writing new keywords for another round"
        elif found(r"Reconsidering screened-out papers"):
            self.step, self.now = "Taking a second look at papers that were screened out", ""
        elif found(r"Search failed"):
            self.now = "arXiv could not be searched"
        elif match := found(r"Search completed\. Found (\d+) relevant papers"):
            self.kept = int(match.group(1))
            self.step, self.now = "Reading the papers that fit", ""
        elif match := found(r"Extracting details (\d+)/(\d+)"):
            self.step, self.now = "Reading the papers that fit", f"Paper {match.group(1)} of {match.group(2)}: key details"
        elif match := found(r"Summarizing (\d+)/(\d+)"):
            self.now = f"Paper {match.group(1)} of {match.group(2)}: summary"
        elif match := found(r"Explaining (\d+)/(\d+)"):
            self.now = f"Paper {match.group(1)} of {match.group(2)}: explanation in plain English"
        elif found(r"Writing topic overview"):
            self.step, self.now = "Writing the overview across the papers", ""
        elif found(r"Pipeline complete"):
            self.step, self.now = "Putting the report together", ""

    def headline(self):
        """The step that is running, as one bold line of Markdown."""
        return f"**{self.step}**"

    def details(self):
        """Under the headline, at most three short lines: the question, the keywords, the counts."""
        lines = []
        if self.question:
            lines.append(f"Searching for: {plain_text(self.question)}")
        if self.keywords:
            lines.append("Keywords: " + " · ".join(f"`{keyword.replace('`', '')}`" for keyword in self.keywords))
        if self.rounds:
            counts = f"{self.kept} of {self.wanted} papers found · {self.screened} screened"
            lines.append(f"{counts} · {plain_text(self.now)}" if self.now else counts)
        elif self.now:
            lines.append(plain_text(self.now))
        return "  \n".join(lines)  # two spaces before the line break: a new line, with no empty line between

    def markdown(self):
        """The whole display: the headline and the details, at most four lines."""
        details = self.details()
        return self.headline() + ("  \n" + details if details else "")

    def summary(self, ranked=None):
        """One line for after the search: how much work it was."""
        kept = self.kept if ranked is None else ranked
        return f"Search rounds: {self.rounds} · papers screened: {self.screened} · papers ranked: {kept}"
