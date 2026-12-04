"""LS.2 Detail: pulls out the task, data, method and results of a paper, each with an exact quote.

Function: extract(paper_text)

Input:
    paper_text (str): the paper's abstract, one numbered sentence per line ([S1], [S2], ...).

Output (dict): four keys, task, data, method and results. Each value is a dict with:
    value (str): a short phrase in your own words.
    quote (str): the sentence of the paper that shows it, copied word for word (without the [S1] tag).
    Sample: {"task": {"value": "3D object detection in fog", "quote": "We detect cars in fog."}, ...}

Every nonempty quote must be found in the paper text, word for word.
Missing information is represented by {"value": "Not specified", "quote": ""}.
Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/details.py      Score it: python3 score.py details
"""
import ollama
import re

if __package__:
    from .utils import read_json
else:
    from utils import read_json

KEYS = ["task", "data", "method", "results"]

instruction = """You are a precise scientific paper information extractor
                Read the provided paper_text and extract exactly four fields:
                task, data, method and results

                Rules:
                1. Use ONLY information explicitly supported by paper_text.
                2. Never invent information or use outside knowledge.
                3. Each field must contain:
                - value: a short, accurate summary in your own words.
                - quote: a sentence label such as "S1", without square brackets.
                4. For available information, output only a label such as "S1" in quote.
                5. If information is missing, use:
                {"value": "Not specified", "quote": ""}
                6. Return ONLY a valid JSON object. No Markdown or explanations.
                7. Output ONE sentence label in quote, except for missing information.
                8. Do not invent a sentence label.
                """

context = """TASK: The main research objective, problem, or question.
            Identify WHAT the researchers aim to investigate or solve.
            Do not confuse the objective with the method.

            DATA:
            The observations, measurements, datasets, samples,
            simulations, or research inputs actually used.
            Identify WHAT information the researchers analyze.
            Do not invent datasets when none are specified.
            A proposed device is not automatically a dataset.

            METHOD:
            The technique, model, algorithm, experiment, system,
            or analytical procedure used to address the task.
            Identify HOW the researchers perform their research.
            Do not confuse the method with the objective.

            RESULTS:
            The actual findings, demonstrated outcomes, or
            observations reported by the current study.
            Identify WHAT the researchers found.
            Do not confuse expected future benefits with actual results.
            Do not treat previous studies' findings as current results.

            4. MISSING INFORMATION
            - Do not invent evidence to fill missing fields.
            - Use {"value": "Not specified", "quote": ""} for missing information.
            - An empty quote is allowed only with "Not specified".

            5. OUTPUT FORMAT
            - Return ONLY a valid JSON object.
            - Use exactly four top-level keys:
            "task", "data", "method", "results".
            - Each field must contain exactly "value" and "quote".
            - All values must be strings.
            - No Markdown, comments, explanations, or extra keys.
            - Each nonempty quote must contain ONE label without square brackets. 
            """

examples = """
            Example Input 1:
            [S1] Anomaly detection is widely used in industrial monitoring to identify abnormal system behavior.
            [S2] Isolation Forest has demonstrated strong performance in detecting anomalies in manufacturing systems, but its application to structural health monitoring remains unexplored.
            [S3] This study applies Isolation Forest to vibration signals collected from highway bridges to identify early-stage structural damage.
            [S4] The experimental data consist of 2,400 vibration measurements collected under normal and damaged structural conditions.
            [S5] The proposed application achieves a damage detection accuracy of 94 percent, compared with 86 percent for conventional threshold-based detection.
            [S6] These findings suggest that machine learning may enable more efficient infrastructure maintenance.
            [S7] Future research will investigate the effectiveness of the method across different bridge types.

            Example Output 1:
            {
                "task": {
                    "value": "Early-stage structural damage detection in highway bridges",
                    "quote": "S3"
                },
                "data": {
                    "value": "2,400 vibration measurements under normal and damaged structural conditions",
                    "quote": "S4"
                },
                "method": {
                    "value": "Application of Isolation Forest to bridge vibration signals",
                    "quote": "S3"
                },
                "results": {
                    "value": "94 percent damage detection accuracy compared with 86 percent for threshold-based detection",
                    "quote": "S5"
                }
            }
                        
            """

output_format = """Output (dict): four keys, task, data, method and results. Each value is a dict with:
                value (str): a short phrase in your own words.
                quote (str): One label such as "S1", without brackets, or "" for missing information.
                Sample: {
                        "task": {"value": "3D object detection in fog", "quote": "S1"}, 
                        "data": {"value": "5,000 foggy road images","quote": "S2"},
                        "method": {"value": "Attention-based convolutional neural network", "quote": "S3"},
                        "results": {"value": "92 percent accuracy, 8 percent improvement over baseline", "quote": "S4"}
                        }

                Before responding, verify:
                - All four fields are present.
                - Every value and quote is a string.
                - Every nonempty quote identifies an existing sentence label in paper_text.
                - Empty quotes occur only with "Not specified".
                - Every specified value is supported by its labeled sentence.
                - The output is valid JSON.
                """


def build_prompt(paper_text):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Paper:
{paper_text}
Output:</query>"""
    return prompt

def text_to_dict(text):
    text = label_sentences(text)
    result = {}
    parts = re.split(r"\[(S\d+)\]", text)

    for i in range(1, len(parts), 2):
        label = parts[i]
        if label in result:
            raise ValueError(f"Duplicate sentence label: {label}")
        result[label] = parts[i + 1].strip()

    return result


def label_sentences(paper_text):
    paper_text = paper_text.strip()

    # Preserve existing labels and original sentence boundaries.
    if re.match(r"\[S\d+\]", paper_text):
        return paper_text

    # Only split text that has not already been labeled.
    paper_text = paper_text.replace("e.g.", "e<dot>g<dot>")
    paper_text = paper_text.replace("i.e.", "i<dot>e<dot>")
    paper_text = paper_text.replace("et al.", "et al<dot>")
    sentences = re.split(r"(?<=[.!?])\s+", paper_text)
    result = []

    for i, sentence in enumerate(sentences, start=1):
        sentence = sentence.replace("<dot>", ".").strip()
        if sentence:
            result.append(f"[S{i}] {sentence}")

    return "\n".join(result)


def extract(paper_text):
    labeled_paper_text = label_sentences(paper_text)
    dict_paper_text = text_to_dict(labeled_paper_text)
    prompt = build_prompt(labeled_paper_text)

    for trial in range(1, 4):
        try:
            result = ollama.generate(
                model="llama3.2", prompt=prompt, format="json",
                options={"num_predict": 500}
            )
            answer = read_json(result["response"])

            if not isinstance(answer, dict) or set(answer) != set(KEYS):
                raise ValueError("Expected exactly four required fields")

            output = {}
            for require in KEYS:
                field = answer[require]
                if not isinstance(field, dict) or set(field) != {"value", "quote"}:
                    raise ValueError(f"Invalid structure for {require}")

                value = field["value"]
                ind = field["quote"]
                if not isinstance(value, str) or not isinstance(ind, str):
                    raise ValueError(f"Invalid types for {require}")
                if not value.strip():
                    raise ValueError(f"Empty value for {require}")

                if value == "Not specified" and ind == "":
                    output[require] = {"value": value, "quote": ""}
                    continue

                if value == "Not specified" or not re.fullmatch(r"S\d+", ind):
                    raise ValueError(f"Invalid quote label for {require}")
                if ind not in dict_paper_text:
                    raise ValueError(f"Unknown sentence label: {ind}")

                quote = dict_paper_text[ind]
                if not quote or quote not in paper_text:
                    raise ValueError(f"Quote is not in original paper: {ind}")
                output[require] = {"value": value, "quote": quote}

            return output

        except Exception as e:
            if trial == 3:
                raise ValueError("Extract failed after 3 attempts") from e


if __name__ == "__main__":
    paper = "[S1] Cameras fail in fog.\n[S2] We test a LiDAR detector on 300 foggy scenes.\n[S3] It finds 20% more cars."
    print(extract(paper))
