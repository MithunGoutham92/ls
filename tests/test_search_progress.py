"""Tests of the short search display (search_progress.py). The messages are from a real search.

Run from the project folder with: python3 -m unittest -v tests.test_search_progress
"""

import unittest

from search_progress import SearchProgress, plain_text

START = [
    "Step 1/8: clarifying the question (waiting for Ollama)...",
    "Clarification finished: How do self-driving cars see the road when it snows?",
    "Step 2/8: generating search keywords (waiting for Ollama)...",
    "Search queries ready: road perception snowy conditions; vehicle perception snowy road; snowy road sensing technology",
    "Step 3/8: No recommended papers. Skipping verification.",
    "Step 4/8: searching arXiv...",
]
ROUND_1 = [
    "Search round 1/5",
    "Search queries: ['road perception snowy conditions', 'vehicle perception snowy road', 'snowy road sensing technology']",
    "Starting arXiv API call...",
    "arXiv API call completed.",
    "Found 3 candidate papers.",
    "Screening 1/3: Advancing Off-Road Autonomous Driving: The Large-Scale ORAD-3D Dataset and Comprehensive Benchmarks",
    "Excluded 2510.16500: relevance grade 1/100.",
    "Screening 2/3: An Efficient Approach to Generate Safe Drivable Space by LiDAR-Camera-HDmap Fusion",
    "Screened out 2410.22314.",
    "Screening 3/3: Tackling Snow-Induced Challenges: Safe Autonomous Lane-Keeping with Robust Reinforcement Learning",
    "Included 2512.12987. Total: 1",
]
ROUND_2 = [
    "Generating fresh follow-up search queries...",
    "Searching with newly generated queries.",
    "Search round 2/5",
    "Search queries: ['snowy road perception', 'snow perception sensing']",
    "Found 2 candidate papers.",
    "Screening 1/2: LIORNet: Self-Supervised LiDAR Snow Removal Framework",
    "Included 2603.19936. Total: 2",
    "Screening 2/2: RADIATE: A Radar Dataset for Automotive Perception in Bad Weather",
    "Included 2010.09076. Total: 3",
]
END = [
    "Reconsidering screened-out papers using relevance grading.",
    "Recovered 2410.22314: relevance grade 80/100.",
    "Search completed. Found 4 relevant papers.",
    "Extracting details 1/4: 2010.09076 (waiting for Ollama)...",
    "Summarizing 1/4: 2010.09076 (waiting for Ollama)...",
    "Explaining 4/4: 2603.19936 (waiting for Ollama)...",
    "Writing topic overview (waiting for Ollama)...",
    "Pipeline complete; formatting report.",
]


def follow(*parts):
    progress = SearchProgress(wanted=5)
    for part in parts:
        for message in part:
            progress.update(message)
    return progress


class SearchProgressTests(unittest.TestCase):
    def test_before_the_first_message(self):
        self.assertEqual(SearchProgress().markdown(), "**Starting the search**")

    def test_question_and_keywords_are_shown_as_soon_as_they_are_known(self):
        self.assertEqual(follow(START[:1]).markdown(), "**Cleaning up the question**")
        self.assertEqual(follow(START).markdown().split("  \n"), [
            "**Searching arXiv**",
            "Searching for: How do self-driving cars see the road when it snows?",
            "Keywords: `road perception snowy conditions` · `vehicle perception snowy road` · `snowy road sensing technology`",
        ])

    def test_screening_shows_the_counts_and_the_paper(self):
        progress = follow(START, ROUND_1[:6])
        lines = progress.markdown().split("  \n")
        self.assertEqual(lines[0], "**Searching arXiv, round 1 of at most 5**")
        self.assertEqual(lines[3], "0 of 5 papers found · 1 screened · Screening paper 1 of 3: "
                                   "Advancing Off-Road Autonomous Driving: The Large-Scale ORAD-3D Dataset…")
        self.assertEqual(follow(START, ROUND_1).markdown().split("  \n")[3][:36], "1 of 5 papers found · 3 screened · S")

    def test_a_new_round_shows_its_own_keywords(self):
        progress = follow(START, ROUND_1, ROUND_2)
        lines = progress.markdown().split("  \n")
        self.assertEqual(lines[0], "**Searching arXiv, round 2 of at most 5**")
        self.assertEqual(lines[2], "Keywords: `snowy road perception` · `snow perception sensing`")
        self.assertTrue(lines[3].startswith("3 of 5 papers found · 5 screened · Screening paper 2 of 2: RADIATE"))
        self.assertEqual(len(progress.all_keywords), 5)  # every keyword set that was searched, once each

    def test_after_the_search_the_papers_are_read(self):
        progress = follow(START, ROUND_1, ROUND_2, END[:4])
        self.assertEqual(progress.kept, 4)  # the count the search itself reports
        lines = progress.markdown().split("  \n")
        self.assertEqual(lines[0], "**Reading the papers that fit**")
        self.assertEqual(lines[3], "4 of 5 papers found · 5 screened · Paper 1 of 4: key details")
        self.assertEqual(follow(START, ROUND_1, ROUND_2, END).markdown().split("  \n")[0], "**Putting the report together**")

    def test_display_never_has_more_than_four_lines(self):
        progress = SearchProgress()
        for message in START + ROUND_1 + ROUND_2 + END:
            progress.update(message)
            self.assertLessEqual(len(progress.markdown().split("  \n")), 4, message)

    def test_a_title_or_a_question_with_markdown_characters_is_shown_as_it_is(self):
        # Without the backslashes, Markdown would drop the stars and turn "$5 ... $20" into a formula.
        progress = follow(["Clarification finished: What can a $5 sensor do that a $20 one can't?",
                           "Search round 1/5",
                           "Screening 1/2: A *very* fast method for __federated__ learning [v2] with `c_1`"])
        lines = progress.markdown().split("  \n")
        self.assertEqual(lines[1], r"Searching for: What can a \$5 sensor do that a \$20 one can't?")
        self.assertEqual(lines[2], r"0 of 5 papers found · 1 screened · Screening paper 1 of 2: "
                                   r"A \*very\* fast method for \_\_federated\_\_ learning \[v2\] with \`c\_1\`")
        self.assertEqual(plain_text("Green Federated Learning: a survey (2023)"), "Green Federated Learning: a survey (2023)")

    def test_summary(self):
        progress = follow(START, ROUND_1, ROUND_2, END)
        self.assertEqual(progress.summary(), "Search rounds: 2 · papers screened: 5 · papers ranked: 4")
        self.assertEqual(progress.summary(ranked=3), "Search rounds: 2 · papers screened: 5 · papers ranked: 3")

    def test_messages_it_does_not_know_change_nothing(self):
        progress = follow(START)
        before = progress.markdown()
        for message in ("Starting arXiv API call...", "something new from a later version", "", "Search queries: not a list"):
            progress.update(message)
        self.assertEqual(progress.markdown(), before)


if __name__ == "__main__":
    unittest.main()
