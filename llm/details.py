"""LS.2 Detail: pulls out the task, data, method and results of a paper, each with an exact quote.

Function: extract(paper_text)

Input:
    paper_text (str): the paper's abstract, one numbered sentence per line ([S1], [S2], ...).

Output (dict): four keys, task, data, method and results. Each value is a dict with:
    value (str): a short phrase in your own words.
    quote (str): the sentence of the paper that shows it, copied word for word (without the [S1] tag).
    Sample: {"task": {"value": "3D object detection in fog", "quote": "We detect cars in fog."}, ...}

Every quote must be found in the paper text, word for word.
Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/details.py      Score it: python3 score.py details
"""
import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

KEYS = ["task", "data", "method", "results"]

instruction = """You extract structured information from academic paper abstracts.
Read ONLY the paper in <query>. Ignore the example's facts.
For task, data, method and results, write a short factual value and select
one sentence ID from the current paper as evidence (for example, "S3").
Do NOT copy the sentence text: Python will retrieve it exactly.
Return all four fields, even when the abstract does not specify one."""

context = """Definitions:
    task: The paper's research problem or objective.
    data: Actual datasets, experiments, samples, trajectories, benchmarks,
          demonstrations, or other material used to evaluate/train the study.
          An algorithm, model, or coordinate representation is NOT a dataset.
    method: The proposed algorithm, model, training method or technical approach.
    results: Reported findings, numerical performance or theoretical outcomes.
Rules:
    1. Base values and evidence only on sentences inside the current <query>.
    2. The quote field contains ONE sentence ID, e.g. "S2", NOT sentence text.
    3. Pick the sentence that best supports each value.
    4. If information is absent, value = "Not specified in abstract";
       still choose the closest relevant sentence ID actually in this paper.
    5. Never invent data, numerical claims, or sentence IDs.
    6. Keep each value concise (prefer fewer than 12 words)."""

examples = """Example Input (illustration only; NOT the paper to analyze):
    [S1] We study robot grasping in cluttered scenes.
    [S2] We use 500 camera images collected from a robot arm.
    [S3] We train a convolutional neural network to predict grasp points.
    [S4] Our method achieves 85% grasp success on the test set.
Example Output:
{
    "task": {"value": "Robot grasping in cluttered scenes", "quote": "S1"},
    "data": {"value": "500 robot camera images", "quote": "S2"},
    "method": {"value": "CNN grasp-point prediction", "quote": "S3"},
    "results": {"value": "85% grasp success", "quote": "S4"}
}
For the actual answer, use ONLY the numbered sentences inside <query>."""

output_format = """Return only a valid JSON object, with no Markdown or extra text.
Use exactly four top-level keys: "task", "data", "method", "results".
Each must contain two nonempty string fields:
    "value": a short factual description;
    "quote": a single existing sentence ID, such as "S1".
Do not copy the original sentence into the quote field.
Never leave a quote field out, including when data is not specified."""


def build_prompt(paper_text):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Paper:
{paper_text}
Output:</query>"""
    return prompt


def extract(paper_text):
    # TODO: write this function. The docstring at the top of this file is the contract.
    # 1. build_prompt(...), call
    #    ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500}),
    #    and read the answer with read_json.
    # 2. Check it: every key in KEYS is a dict with a str value and a quote that is not empty and is in paper_text, word for word.
    #    Ask again (up to 3 tries) if it fails, then raise ValueError.
    # 3. Return a dict with, for each key, {"value": ..., "quote": ...}.
    import re

    prompt = build_prompt(paper_text)

    sentences = {}
    for line in paper_text.splitlines():
        match = re.fullmatch(r"\s*\[(S\d+)\]\s*(.*?)\s*", line)
        if match and match.group(2):
            sentences[match.group(1)] = match.group(2)

    if not sentences:
        raise ValueError("No numbered sentences found in paper_text")

    # Keep independently verified fields when a different field needs a retry.
    accepted = {}
    feedback = ""

    for attempt in range(3):
        request_prompt = prompt
        if feedback:
            request_prompt += (
                "\n<correction>\n"
                + feedback
                + "\nReturn a complete JSON object with all four categories. "
                "Every quote must be a single sentence ID from the current paper."
                "\n</correction>"
            )

        output = ollama.generate(
            model="llama3.2",
            prompt=request_prompt,
            format="json",
            options={"num_predict": 500, "temperature": 0}
        )
        answer = read_json(output.response)

        problems = []

        for key in KEYS:
            if key in accepted:
                continue

            item = answer.get(key)
            if not isinstance(item, dict):
                problems.append(f"{key} is missing or is not an object")
                continue

            value = item.get("value")
            reference = item.get("quote")
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{key}.value must be a nonempty string")
                continue
            if not isinstance(reference, str) or not reference.strip():
                problems.append(f"{key}.quote must be a sentence ID")
                continue

            ref = reference.strip()
            quote = None

            # Preferred: S3 / [S3]. Allow a label followed by explanatory text.
            ref_match = re.fullmatch(r"\[?(S\d+)\]?", ref, flags=re.I)
            if not ref_match:
                ref_match = re.match(r"^\[?(S\d+)\]?\s*[:\-]\s*.+$", ref, flags=re.I)
            if ref_match:
                sentence_id = "S" + str(int(ref_match.group(1)[1:]))
                quote = sentences.get(sentence_id)
            else:
                # Also handle an exact sentence or a unique verbatim substring.
                matches = [s for s in sentences.values() if ref == s or (
                    len(ref) >= 20 and ref in s
                )]
                if len(matches) == 1:
                    quote = matches[0]

            if quote is None or quote not in paper_text:
                problems.append(f"{key}.quote must reference one of {', '.join(sentences)}")
                continue

            accepted[key] = {"value": value.strip(), "quote": quote}

        if len(accepted) == len(KEYS):
            return {key: accepted[key] for key in KEYS}

        missing = [key for key in KEYS if key not in accepted]
        feedback = (
            "Your previous response was incomplete or invalid. "
            "Repair these categories: " + ", ".join(missing) + ". "
            "Issues: " + "; ".join(problems) + ". "
            "Available sentence IDs: " + ", ".join(sentences) + ". "
            "Do not use the example's wording or evidence."
        )

    raise ValueError("LLM failed to return valid details after 3 attempts")


if __name__ == "__main__":
    paper = "[S1] Cameras fail in fog.\n[S2] We test a LiDAR detector on 300 foggy scenes.\n[S3] It finds 20% more cars."
    print(extract(paper))
