"""LS.6 Explainer: explains a paper to a reader who is not an expert, with one quote as evidence.

Function: explain(paper_text, audience)

Input:
    paper_text (str): the paper's abstract, one numbered sentence per line ([S1], [S2], ...).
    audience (str): who will read the explanation, such as "a high school student".

Output (dict):
    explanation (str): two to four short sentences in plain words, with no new facts.
    quote (str): the sentence of the paper that the explanation leans on most,
                 copied word for word (without the [S1] tag).
    Sample: {"explanation": "Cameras on self-driving cars see badly in fog. ...",
             "quote": "Cameras fail in fog."}

Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/explainer.py      Score it: python3 score.py explainer
"""
import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

instruction = """You are a teacher. Analyze the abstract and choose the most important sentence in the academic paper to quote. Explain the key idea in plain English for the given audience in the query."""

context = """
Rules for the quote:
- Choose the most important sentence from the paper abstract that your explanation should depend on most.
- Copy that whole sentence exactly, character for character. Do not change, shorten or join sentences.
- Leave out the tag at the start of the sentence, such as [S1].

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
Output: {"quote": "We present six principles for the design of generative AI applications that address unique characteristics of generative AI UX and offer new interpretations and extensions of known issues in the design of AI applications.", "explanation": "Apps that use AI to create things like text or pictures are hard to design well. The researchers wrote six rules to help designers make these apps safe and easy to use. Each rule comes with practical ways to follow it."}

Audience: a high school student
Paper:
[S1] While text entry is an essential and frequent task in Augmented Reality (AR) applications, devising an efficient and easy-to-use text entry method for AR remains an open challenge.
[S2] This research presents STAR, a smartphone-analogous AR text entry technique that leverages a user's familiarity with smartphone two-thumb typing.
[S3] With STAR, a user performs thumb typing on a virtual QWERTY keyboard that is overlain on the skin of their hands.
[S4] During an evaluation study of STAR, participants achieved a mean typing speed of 21.9 WPM (i.e., 56% of their smartphone typing speed), and a mean error rate of 0.3% after 30 minutes of practice.
[S5] We further analyze the major factors implicated in the performance gap between STAR and smartphone typing, and discuss ways this gap could be narrowed.
Output: {"quote": "During an evaluation study of STAR, participants achieved a mean typing speed of 21.9 WPM (i.e., 56% of their smartphone typing speed), and a mean error rate of 0.3% after 30 minutes of practice.", "explanation": "Typing is hard when you wear glasses that put digital pictures on top of the real world. The researchers made STAR, which shows a keyboard on your hands so you can type with two thumbs, like on a phone. After 30 minutes of practice, people typed 21.9 words per minute with very few mistakes."}
"""

output_format = """Return only one JSON object with exactly these two keys:
{"quote": "<the most important sentence copied from the paper>", "explanation": "<your explanation>"}
The exact quote must be in the abstract.
"""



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

    Asks the llama3.2 model for an explanation and a supporting quote, and
    checks the answer. If the answer cannot be used, asks again, up to
    3 tries.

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
  
    prompt = build_prompt(paper_text, audience)
    tries = 3

    while tries > 0:
        tries -= 1
        output = ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500})
        answer = read_json(output["response"])
        explanation = answer.get("explanation")
        quote = answer.get("quote")

        if isinstance(explanation, str) and isinstance(quote, str):
            explanation = explanation.strip()
            quote = quote.strip()
            words = len(explanation.split())
            if quote and quote in paper_text and 10 <= words <= 100:
                return {"explanation": explanation, "quote": quote}


    raise ValueError("no usable explanation after 3 tries")


if __name__ == "__main__":
    paper = "Generative AI applications present unique design challenges. As generative AI technologies are increasingly being incorporated into mainstream applications, there is an urgent need for guidance on how to design user experiences that foster effective and safe use. We present six principles for the design of generative AI applications that address unique characteristics of generative AI UX and offer new interpretations and extensions of known issues in the design of AI applications. Each principle is coupled with a set of design strategies for implementing that principle via UX capabilities or through the design process. The principles and strategies were developed through an iterative process involving literature review, feedback from design practitioners, validation against real-world generative AI applications, and incorporation into the design process of two generative AI applications. We anticipate the principles to usefully inform the design of generative AI applications by driving actionable design recommendations."
    print(explain(paper, "an elementary school student"))
