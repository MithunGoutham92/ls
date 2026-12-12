"""Grade papers for relevance and provide ranking helpers.

The main pipeline uses grade_papers(question, paper_list, aspect) and sorts the
returned one-based paper positions by grade. Each paper is retried up to three
times; a paper that cannot be graded is omitted without stopping the batch.
"""

import json

import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

MODEL = "llama3.2"
MAX_ATTEMPTS = 3

GRADE_SCHEMA = {
    "type": "object",
    "properties": {
        "grade": {"type": "integer"},
        "reason": {"type": "string"},
    },
    "required": ["grade", "reason"],
    "additionalProperties": False,
}

INSTRUCTION = """You are an academic research assistant evaluating a paper's relevance.
Use only the supplied paper text, not outside knowledge. Consider its actual
research objective, methods, data, and findings. Identify the specific subject
and task in the question. If the paper studies a different subject, assign a
score below 30 even if it uses a similar method or addresses similar noise,
data, or evaluation conditions. Give a score of at least 50 only if the paper
studies the question's subject and addresses at least part of its task.
Evaluate relevance, not paper quality. Return a JSON object with an integer grade from 0 to 100 and a
concise reason supported by the supplied text."""

DEFINITIONS = """Relevance scale:
90-100: directly addresses the research question.
70-89: highly relevant but does not address every part.
50-69: partially relevant or offers a useful method.
30-49: related topic but a different research objective.
1-29: very limited relevance.
0: completely unrelated."""


def build_prompt(question, paper_text):
    """Build the grading prompt for one paper."""
    return f"""{INSTRUCTION}

{DEFINITIONS}

Research question: {question}

Paper text:
{paper_text}

Return only the required JSON object."""


def _response_text(result):
    """Extract generated text from the Ollama response object or mapping."""
    if isinstance(result, dict):
        text = result.get("response")
    else:
        text = getattr(result, "response", None)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Ollama returned an empty response.")
    return text


def _parse_and_validate(raw_text):
    """Parse one model response and enforce the grade/reason contract."""
    answer = read_json(raw_text)
    if not isinstance(answer, dict):
        raise ValueError("The grading response must be a JSON object.")

    grade = answer.get("grade")
    reason = answer.get("reason")
    if type(grade) is not int or not 0 <= grade <= 100:
        raise ValueError("grade must be an integer from 0 to 100.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("reason must be non-empty text.")
    return {"grade": grade, "reason": reason.strip()}


def grade_papers(question: str, paper_list: list, Grading_Aspect: str) -> dict:
    """Grade papers on one aspect; keys in the result are one-based positions.

    Invalid input raises ValueError. A paper that still fails after three model
    attempts is omitted, and grading continues with the remaining papers.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string.")
    if not isinstance(paper_list, list):
        raise ValueError("paper_list must be a list.")
    if not isinstance(Grading_Aspect, str) or not Grading_Aspect:
        raise ValueError("Grading_Aspect must be a non-empty string.")

    grades = {}
    for position, paper in enumerate(paper_list, start=1):
        if not isinstance(paper, dict):
            continue
        paper_text = paper.get(Grading_Aspect)
        if not isinstance(paper_text, str) or not paper_text.strip():
            continue

        title = paper.get("title")
        if isinstance(title, str) and title.strip():
            paper_text = f"Title: {title}\n\nAbstract:\n{paper_text}"
        prompt = build_prompt(question.strip(), paper_text)
        for _ in range(MAX_ATTEMPTS):
            try:
                result = ollama.generate(
                    model=MODEL,
                    prompt=prompt,
                    format=GRADE_SCHEMA,
                    options={"temperature": 0, "num_predict": 300},
                )
                grades[position] = _parse_and_validate(_response_text(result))
                break
            except Exception:
                # Retry this paper; after the final failed attempt, omit it.
                continue

    return grades


def rank_papers(grades_dict: dict) -> dict:
    """Sort grade results descending; supports single grades and legacy mean grades."""
    if not isinstance(grades_dict, dict):
        raise ValueError("grades_dict must be a dictionary.")

    def score(item):
        value = item[1]
        if not isinstance(value, dict):
            return -1
        grade = value.get("mean_grade", value.get("grade", -1))
        return grade if isinstance(grade, (int, float)) else -1

    return dict(sorted(grades_dict.items(), key=score, reverse=True))


def grade_multiple_aspects(question: str, paper_list: list, Grading_Aspects: list) -> dict:
    """Grade each requested aspect and calculate a mean from successful grades."""
    if not isinstance(Grading_Aspects, list) or not Grading_Aspects:
        raise ValueError("Grading_Aspects must be a non-empty list.")

    all_grades = {}
    for aspect in Grading_Aspects:
        aspect_grades = grade_papers(question, paper_list, aspect)
        for position, result in aspect_grades.items():
            all_grades.setdefault(position, {})[aspect] = result

    for result in all_grades.values():
        scores = [
            aspect_result["grade"]
            for aspect_result in result.values()
            if isinstance(aspect_result, dict)
            and type(aspect_result.get("grade")) is int
        ]
        if scores:
            result["mean_grade"] = sum(scores) / len(scores)

    return all_grades


if __name__ == "__main__":
    sample_question = "How do machine-learning models predict antimicrobial activity in peptides?"
    sample_papers = [
        {
            "title": "Example antimicrobial peptide prediction study",
            "paper_text": (
                "[S1] We develop a machine-learning model to predict antimicrobial "
                "activity from peptide sequences.\n"
                "[S2] The model is evaluated on experimentally measured peptide activity."
            ),
        }
    ]
    sample_grades = grade_papers(sample_question, sample_papers, "paper_text")
    print(rank_papers(sample_grades))
