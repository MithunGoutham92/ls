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

instruction = """Explain the paper's main point to the audience above, and back it up with one sentence from the paper."""
               #"""TODO: say who the LLM is and what it must do."""

context = """
Rules for "explanation"
- Two to four short sentences (10 to 100 words), in plain words the audience already knows.
- Define any technical term the first time you use it, or avoid it.
- Use only facts that appear in the paper. Do not add new facts, numbers, causes, or results.

Rules for "quote"
- Choose the single sentence from the paper that your explanation leans on most.
- Copy it word for word: same words, same order, same punctuation. Do not fix or shorten it.
- Leave out the [S1]-style tag. Copy only the sentence itself.
- Exactly one sentence.
        """
#"""TODO: the labels, rules and facts the LLM needs."""

examples = """
Paper:
[S1] Cameras fail in fog.
[S2] We add radar to a self-driving car's sensors.
[S3] Crash rates in fog dropped by half.
Audience: a high school student
Output:
{"explanation": "Cameras on self-driving cars see badly in fog. 
The researchers added radar, which can sense objects through fog. 
With radar, the cars crashed half as often in fog.", "quote": "Crash rates in fog dropped by half."}
"""
#"""TODO: a few examples of input and the exact output you want."""

output_format = """Reply with only a json object, no other text, no code fences:
{"explanation": "...", "quote": "..."}"""

#"""TODO: the exact JSON the LLM must return."""


def build_prompt(paper_text, audience):
    prompt = f"""<query>Audience: {audience}
<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
Paper:
{paper_text}
Output:</query>"""
    return prompt


def explain(paper_text, audience):
    prompt = build_prompt(paper_text, audience)
    counter = 0
    while counter < 3:
        counter += 1
        output = ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500})
        answer = read_json(output.response)
        explanation = answer.get("explanation")
        quote = answer.get("quote")
        if (isinstance(explanation, str)  and explanation.strip()
            and isinstance(quote, str)  and quote.strip()
            and quote in paper_text):
            return answer
    raise ValueError("The process is running too long.")
    




if __name__ == "__main__":
    paper1 = "[S1] Cameras fail in fog.\n[S2] We test a LiDAR detector on 300 foggy scenes.\n[S3] It finds 20% more cars."
    print(explain(paper1, "a high school student"))
    paper2 = "[S1] Autonomous driving systems often degrade under adverse visibility conditions-such as rain, nighttime, or snow-where online scene geometry (e.g., lane dividers, road boundaries, and pedestrian crossings) becomes sparse or fragmented.\n[S2] While high-definition (HD) maps can provide missing structural context, they are costly to construct and maintain at scale.\n[S3] We propose Localization-Guided Foreground Augmentation (LG-FA), a lightweight and plug-and-play inference module that enhances foreground perception by enriching geometric context online.\n[S4] LG-FA: (i) incrementally constructs a sparse global vector layer from per-frame Bird's-Eye View (BEV) predictions; (ii) estimates ego pose via class-constrained geometric alignment, jointly improving localization and completing missing local topology; and (iii) reprojects the augmented foreground into a unified global frame to improve per-frame predictions.\n[S5] Experiments on challenging nuScenes sequences demonstrate that LG-FA improves the geometric completeness and temporal stability of BEV representations, reduces localization error, and produces globally consistent lane and topology reconstructions.\n[S6] The module can be seamlessly integrated into existing BEV-based perception systems without backbone modification.\n[S7] By providing a reliable geometric context prior, LG-FA enhances temporal consistency and supplies stable structural support for downstream modules such as tracking and decision-making."
    print(explain(paper2, "a high school studnet"))
