"""Topic overview tests, with Ollama mocked. Run from the project folder with python -m unittest -v tests.test_topic_explainer."""

import json
import unittest
from unittest.mock import patch

import research_pipeline
from llm import topic_explainer
from llm.topic_explainer import explain_topic

PAPERS = [
    {"rank": 2, "title": "Chunk size and answer quality",
     "paper_text": "[S1] We study how chunk size affects answer accuracy in retrieval systems.\n"
                   "[S2] Chunks of 256 to 512 tokens gave the most accurate answers.",
     "summary": "- Chunk size changes answer accuracy. [S1]", "explanation": "Size matters."},
    {"rank": 1, "title": "Semantic chunking for RAG",
     "paper_text": "[S1] Retrieval-augmented generation depends on how documents are split.\n"
                   "[S2] We compare fixed-size and semantic chunking on three QA datasets.\n"
                   "[S3] Semantic chunking improves retrieval recall by 9%.",
     "summary": "- Semantic chunking raises recall. [S3]", "explanation": "Splitting matters."},
]
GOOD_CLAIMS = [
    {"text": "Semantic chunking improved retrieval recall by 9%.", "citations": ["#1 S3"]},
    {"text": "Chunks of 256 to 512 tokens gave the most accurate answers.", "citations": ["#2 S2"]},
]


def reply(payload):
    return {"response": json.dumps(payload)}


class FakeOllama:
    """Answers the claims call, the question-terms check and the support check,
    recording every prompt and option."""

    def __init__(self, claims, verdicts=None, discusses=True):
        self.claims, self.verdicts, self.discusses, self.calls = claims, verdicts, discusses, []

    def __call__(self, *, model, prompt, format, options):
        self.calls.append({"prompt": prompt, "options": options})
        if "discusses" in format["properties"]:
            return reply({"discusses": self.discusses})
        if "supported" in format["properties"]:
            self.checks = getattr(self, "checks", 0) + 1
            verdicts = self.verdicts or []
            return reply({"supported": verdicts[self.checks - 1] if verdicts else True})
        return reply({"claims": self.claims})


def run_topic(fake, papers=PAPERS, question="How does chunking affect RAG?"):
    with patch.object(topic_explainer.ollama, "generate", side_effect=fake):
        return explain_topic(question, papers, "a new student")


# Modeled on a real run: the claim takes "data", "chunking" and "improves" from the
# question, but its cited sentence (#1 S1 below) mentions none of them.
DRIFT_QUESTION = "Find papers on how data chunking improves RAG performance"
DRIFT_CLAIM = {"text": "Data chunking can improve how documents are split for generation.",
               "citations": ["#1 S1"]}


class TopicExplainerTests(unittest.TestCase):
    def test_each_claim_cites_exact_abstract_sentences(self):
        overview = run_topic(FakeOllama(GOOD_CLAIMS))
        self.assertEqual(overview["text"],
                         "Semantic chunking improved retrieval recall by 9%. [#1 S3] "
                         "Chunks of 256 to 512 tokens gave the most accurate answers. [#2 S2]")
        self.assertEqual(overview["evidence"], {
            "#1 S3": "Semantic chunking improves retrieval recall by 9%.",
            "#2 S2": "Chunks of 256 to 512 tokens gave the most accurate answers.",
        })

    def test_one_claim_can_cite_several_papers(self):
        claim = {"text": "Both papers find that how text is chunked changes retrieval results.",
                 "citations": ["#1 S2", "#2 S1"]}
        overview = run_topic(FakeOllama([claim]))
        self.assertEqual(list(overview["evidence"]), ["#1 S2", "#2 S1"])

    def test_drops_unknown_citations_and_off_topic_claims(self):
        claims = [
            {"text": "Designers should follow six principles for generative AI apps.",
             "citations": ["#1 S1"]},
            {"text": "Chunk size changes answer accuracy in these systems.", "citations": ["#9 S1"]},
            *GOOD_CLAIMS[:1],
        ]
        overview = run_topic(FakeOllama(claims))
        self.assertEqual([c["text"] for c in overview["claims"]], [GOOD_CLAIMS[0]["text"]])

    def test_drops_claims_the_support_check_rejects(self):
        overview = run_topic(FakeOllama(GOOD_CLAIMS, verdicts=[True, False]))
        self.assertEqual(overview["claims"], [GOOD_CLAIMS[0]])

    def test_returns_none_when_nothing_is_verified(self):
        fake = FakeOllama(GOOD_CLAIMS, verdicts=[False] * 4)
        self.assertIsNone(run_topic(fake))
        self.assertEqual(len(fake.calls), 6)  # two attempts: one claims call and two checks each

    def test_same_papers_give_the_same_request(self):
        first, second = FakeOllama(GOOD_CLAIMS), FakeOllama(GOOD_CLAIMS)
        run_topic(first, PAPERS)
        run_topic(second, list(reversed(PAPERS)))
        self.assertEqual(first.calls, second.calls)
        for call in first.calls:
            self.assertEqual((call["options"]["temperature"], call["options"]["seed"]), (0, 42))
        self.assertLess(first.calls[0]["prompt"].index("#1 S1"), first.calls[0]["prompt"].index("#2 S1"))

    def test_flagged_claim_is_dropped_when_model_says_not_discussed(self):
        fake = FakeOllama([DRIFT_CLAIM, GOOD_CLAIMS[0]], discusses=False)
        overview = run_topic(fake, question=DRIFT_QUESTION)
        self.assertEqual(overview["claims"], [GOOD_CLAIMS[0]])
        asked = [c["prompt"] for c in fake.calls if "discuss all of these" in c["prompt"]]
        self.assertEqual(len(asked), 1)  # only the flagged claim gets the extra question
        self.assertIn("discuss all of these: data, chunking, improves?", asked[0])

    def test_flagged_claim_is_kept_when_model_says_discussed(self):
        # Different words with the same meaning must not cost a good claim.
        overview = run_topic(FakeOllama([DRIFT_CLAIM], discusses=True), question=DRIFT_QUESTION)
        self.assertEqual(overview["claims"], [DRIFT_CLAIM])

    def test_claims_that_cite_question_words_get_no_extra_call(self):
        fake = FakeOllama(GOOD_CLAIMS, discusses=False)
        self.assertEqual(run_topic(fake)["claims"], GOOD_CLAIMS)
        self.assertFalse(any("discuss all of these" in c["prompt"] for c in fake.calls))

    def test_request_words_in_the_question_are_not_flagged(self):
        claim = {"text": "Find that semantic chunking improves retrieval recall.", "citations": ["#1 S3"]}
        sources = {"#1 S3": "Semantic chunking improves retrieval recall by 9%."}
        self.assertEqual(topic_explainer._missing_question_terms(
            claim, "Find papers on semantic chunking", sources), [])

    def test_needs_two_papers_and_survives_ollama_errors(self):
        with patch.object(topic_explainer.ollama, "generate") as generate:
            self.assertIsNone(explain_topic("q", PAPERS[:1], "a student"))
            generate.assert_not_called()
            generate.side_effect = topic_explainer.ollama.ResponseError("down")
            self.assertIsNone(explain_topic("q", PAPERS, "a student"))


class PipelineAdditionTests(unittest.TestCase):
    REPORT = {"original_question": "q", "clarified_question": "q", "queries": ["q"],
              "ranking": PAPERS, "warnings": []}

    def test_report_is_unchanged_without_an_overview(self):
        before = research_pipeline.format_report(self.REPORT)
        self.assertEqual(research_pipeline.format_report(dict(self.REPORT, topic_overview=None)), before)
        self.assertNotIn("OVERVIEW", before)

    def test_report_adds_overview_section(self):
        overview = {"text": "Claim. [#1 S3]", "claims": [], "evidence": {"#1 S3": "Quote."}}
        text = research_pipeline.format_report(dict(self.REPORT, topic_overview=overview))
        self.assertIn('OVERVIEW ACROSS THESE PAPERS\nClaim. [#1 S3]\nAbstract evidence:\n- [#1 S3] "Quote."', text)

    def test_failure_or_switch_off_never_stops_the_pipeline(self):
        warnings = []
        with patch.object(research_pipeline, "explain_topic", side_effect=RuntimeError("boom")):
            self.assertIsNone(research_pipeline.add_topic_overview("q", PAPERS, warnings))
        self.assertEqual(warnings, ["Topic overview failed (boom)."])
        with (patch.object(research_pipeline, "ENABLE_TOPIC_OVERVIEW", False),
              patch.object(research_pipeline, "explain_topic") as explain):
            self.assertIsNone(research_pipeline.add_topic_overview("q", PAPERS, []))
        explain.assert_not_called()


if __name__ == "__main__":
    unittest.main()
