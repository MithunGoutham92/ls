"""LS.6 Explainer: explains a paper to a reader who is not an expert, with one quote as evidence.

Function: explain(paper_text, audience)

Input:
    paper_text (str): the paper's abstract, one numbered sentence per line ([S1], [S2], ...).
    audience (str): who will read the explanation, such as "a high school student".

Output (dict):
    explanation (str): two to four short sentences in plain words, with no new facts.
    quote (str): the sentence of the paper that the explanation leans on most,
                 word for word (without the [S1] tag).
    Sample: {"explanation": "Cameras on self-driving cars see badly in fog. ...",
             "quote": "Cameras fail in fog."}

The LLM only names the sentence by its label (such as "S1"); the code copies the
sentence from paper_text. Copying it in code means the quote always matches the
abstract, even when the sentence has double quotes or backslashes, which the LLM
does not copy correctly inside its JSON answer.

Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/explainer.py      Score it: python3 score.py explainer
"""
import re

import ollama

if __package__:
    from .utils import read_json, split_sentences
else:
    from utils import read_json, split_sentences

instruction = """You are a teacher. Analyze the abstract and choose the most important sentence in the academic paper. Explain the key idea in plain English for the given audience in the query."""

context = """
Each sentence of the paper starts with a label in square brackets: [S1], [S2], [S3], and so on.

Rules for the sentence:
- Choose the most important sentence from the paper abstract that your explanation should depend on most.
- Give only its label, such as S3, without square brackets. Do not copy the sentence.
- Only use a label that appears in the paper.

Rules for the explanation:
- Explain the key idea to help the given audience clearly understand the insights of the research paper.
- Write two to four short sentences, 30 to 80 words in total.
- Use plain, everyday words that the audience knows. Replace technical terms with simple ones.
- Use only facts that are in the paper. Do not add facts, numbers or opinions.
"""

examples = """Audience: a high school student
Paper:
[S1] Generative AI applications present unique design challenges.
[S2] As generative AI technologies are increasingly being incorporated into mainstream applications, there is an urgent need for guidance on how to design user experiences that foster effective and safe use.
[S3] We present six principles for the design of generative AI applications that address unique characteristics of generative AI UX and offer new interpretations and extensions of known issues in the design of AI applications.
[S4] Each principle is coupled with a set of design strategies for implementing that principle via UX capabilities or through the design process.
[S5] The principles and strategies were developed through an iterative process involving literature review, feedback from design practitioners, validation against real-world generative AI applications, and incorporation into the design process of two generative AI applications.
[S6] We anticipate the principles to usefully inform the design of generative AI applications by driving actionable design recommendations.
Output: {"sentence": "S3", "explanation": "Apps that use AI to create things like text or pictures are hard to design well. The researchers wrote six rules to help designers make these apps safe and easy to use. Each rule comes with practical ways to follow it."}

Audience: a high school student
Paper:
[S1] While text entry is an essential and frequent task in Augmented Reality (AR) applications, devising an efficient and easy-to-use text entry method for AR remains an open challenge.
[S2] This research presents STAR, a smartphone-analogous AR text entry technique that leverages a user's familiarity with smartphone two-thumb typing.
[S3] With STAR, a user performs thumb typing on a virtual QWERTY keyboard that is overlain on the skin of their hands.
[S4] During an evaluation study of STAR, participants achieved a mean typing speed of 21.9 WPM (i.e., 56% of their smartphone typing speed), and a mean error rate of 0.3% after 30 minutes of practice.
[S5] We further analyze the major factors implicated in the performance gap between STAR and smartphone typing, and discuss ways this gap could be narrowed.
Output: {"sentence": "S4", "explanation": "Typing is hard when you wear glasses that put digital pictures on top of the real world. The researchers made STAR, which shows a keyboard on your hands so you can type with two thumbs, like on a phone. After 30 minutes of practice, people typed 21.9 words per minute with very few mistakes."}
"""

output_format = """Return only one JSON object with exactly these two keys:
{"sentence": "<the label of the most important sentence, such as S3>", "explanation": "<your explanation>"}
The label must be one of the labels in the paper.
"""


def label_sentences(paper_text):
    """Returns a dict from label to sentence, such as {"S1": "Cameras fail in fog."}.

    paper_text normally already has labels ([S1], [S2], ...), one sentence per line.
    If it has none, the sentences are numbered here, the same way arxiv_api.py does.
    """
    labeled = dict(re.findall(r"^\[(S\d+)\]\s*(.*?)\s*$", paper_text, re.MULTILINE))
    if labeled:
        return labeled
    return {"S" + str(number): sentence
            for number, sentence in enumerate(split_sentences(paper_text), start=1)}


def labeled_text(sentences):
    """Writes the sentences back out as "[S1] ...", one per line, for the prompt."""
    return "\n".join("[" + label + "] " + sentence for label, sentence in sentences.items())



def build_prompt(paper_text, audience):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Audience: {audience}
Paper:
{paper_text}
Output:</query>"""
    return prompt


def explain(paper_text, audience):
    """Explain a paper in plain words for an audience, with one quote as evidence.

    Asks the llama3.2 model for an explanation and the label of the sentence
    it leans on most, and checks the answer. The quote is that sentence, copied
    from paper_text by the code. If the answer cannot be used, or Ollama
    reports an error, asks again, up to 3 tries.

    Args:
        paper_text (str): The paper's abstract, one numbered sentence per
            line ([S1], [S2], ...).
        audience (str): Who will read the explanation, such as
            "a high school student".

    Returns:
        dict: A dict with two keys:
            explanation (str): The paper explained in plain words,
                10 to 100 words long.
            quote (str): One sentence copied word for word from
                paper_text, without its [S#] tag.

    Raises:
        ValueError: If none of the 3 answers passes the checks.
    """
  
    sentences = label_sentences(paper_text)
    prompt = build_prompt(labeled_text(sentences), audience)
    tries = 3
    last_problem = "no answer"

    while tries > 0:
        tries -= 1
        try:
            output = ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500})
        except ollama.ResponseError as error:
            # For example "token repeat limit reached": a new try usually works.
            last_problem = "Ollama error: " + str(error)
            continue
        answer = read_json(output["response"])
        explanation = answer.get("explanation")
        label = answer.get("sentence")

        if not isinstance(explanation, str) or not isinstance(label, str):
            last_problem = "the answer did not have 'sentence' and 'explanation' as text"
            continue
        explanation = explanation.strip()
        # Accept "S3" and also "[S3]" or "s3".
        label = label.strip().strip("[]").upper()
        words = len(explanation.split())
        if label not in sentences:
            last_problem = "the sentence label " + repr(label) + " is not in the paper"
        elif not 10 <= words <= 100:
            last_problem = "the explanation has " + str(words) + " words"
        elif sentences[label] not in paper_text:
            last_problem = "sentence " + label + " could not be found in the paper text"
        else:
            return {"explanation": explanation, "quote": sentences[label]}

    raise ValueError("no usable explanation after 3 tries. Last problem: " + last_problem)


if __name__ == "__main__":
    paper = "Generative AI applications present unique design challenges. As generative AI technologies are increasingly being incorporated into mainstream applications, there is an urgent need for guidance on how to design user experiences that foster effective and safe use. We present six principles for the design of generative AI applications that address unique characteristics of generative AI UX and offer new interpretations and extensions of known issues in the design of AI applications. Each principle is coupled with a set of design strategies for implementing that principle via UX capabilities or through the design process. The principles and strategies were developed through an iterative process involving literature review, feedback from design practitioners, validation against real-world generative AI applications, and incorporation into the design process of two generative AI applications. We anticipate the principles to usefully inform the design of generative AI applications by driving actionable design recommendations."
    print(explain(paper, "an elementary school student"))
