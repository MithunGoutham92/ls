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
                - quote: a sentence label such as [S1] in quotes.
                4.Only output labels such as [S1] in quotes. Do not output other characters
                5. If information is missing, use:
                {"value": "Not specified", "quote": ""}
                6. Return ONLY a valid JSON object. No Markdown or explanations.
                7. Only output ONE sentence label in quote.
                8. DO NOT invent an unexisted sentence label.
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
            - No empty quote is permitted.

            5. OUTPUT FORMAT
            - Return ONLY a valid JSON object.
            - Use exactly four top-level keys:
            "task", "data", "method", "results".
            - Each field must contain exactly "value" and "quote".
            - All values must be strings.
            - No Markdown, comments, explanations, or extra keys.
            - Each quote only have ONE sentence label, DO NOT output several labels. 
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
                quote (str): Only the tags, S1, S2.
                Sample: {
                        "task": {"value": "3D object detection in fog", "quote": "S1"}, 
                        "data": {"value": "5,000 foggy road images","quote": "S2"},
                        "method": {"value": "Attention-based convolutional neural network", "quote": "S3"}
                        "results": {"value": "92 percent accuracy, 8 percent improvement over baseline", "quote": "S4"}
                        }

                Before responding, verify:
                - All four fields are present.
                - Every value and quote is a string.
                - Every nonempty quote appears exactly in paper_text.
                - Every value is supported by its quote.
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
    text = text.strip()
    result = {}

    if re.match(r"\[S\d+\]", text):
        # Text already contains sentence labels
        parts = re.split(r"\[(S\d+)\]", text)

        for i in range(1, len(parts), 2):
            result[parts[i]] = parts[i + 1].strip()

    else:
        # Protect common abbreviations
        text = text.replace("e.g.", "e<dot>g<dot>")
        text = text.replace("i.e.", "i<dot>e<dot>")

        # Split text into sentences
        sentences = re.split(r"(?<=[.!?])\s+", text)

        # Convert sentences into a dictionary
        for i, sentence in enumerate(sentences, start=1):
            result[f"S{i}"] = sentence.replace("<dot>", ".").strip()

    return result

def label_sentences(paper_text):
    paper_text = paper_text.strip()

    # Remove existing sentence labels, if any
    paper_text = re.sub(r"\[S\d+\]\s*", "", paper_text)

    # Protect common abbreviations
    paper_text = paper_text.replace("e.g.", "e<dot>g<dot>")
    paper_text = paper_text.replace("i.e.", "i<dot>e<dot>")
    paper_text = paper_text.replace("et al.", "et al<dot>")

    # Split text into sentences
    sentences = re.split(r"(?<=[.!?])\s+", paper_text)

    # Add sentence labels
    result = []

    for i, sentence in enumerate(sentences, start=1):
        sentence = sentence.replace("<dot>", ".").strip()
        result.append(f"[S{i}] {sentence}")

    return "\n".join(result)

def extract(paper_text):
    # TODO: write this function. The docstring at the top of this file is the contract.
    # 1. build_prompt(...), call
    #    ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500}),
    #    and read the answer with read_json.
    # 2. Check it: every key in KEYS is a dict with a str value and a quote that is not empty and is in paper_text, word for word.
    #    Ask again (up to 3 tries) if it fails, then raise ValueError.
    # 3. Return a dict with, for each key, {"value": ..., "quote": ...}.
    labeled_paper_text = label_sentences(paper_text)
    dict_paper_text = text_to_dict(labeled_paper_text)
    prompt = build_prompt(labeled_paper_text)
    valid = False
    trial = 0
    require_list = ["task", "data", "method", "results"]
    while not valid:
        result = ollama.generate(model='llama3.2', prompt=prompt, format="json", options={"num_predict": 500})
        # print(result)
        answer = read_json(result["response"])
        # print(answer)

        # Try again to up to 3 trials
        trial += 1
        if trial > 3:
            valid = True
            raise ValueError("Extract Went Wrong")

        # Check it list
        for require in require_list:
            if not require in answer.keys():
                valid = False
                break
            elif not answer[require]["quote"]:
                valid = False
                break
            elif answer[require]["quote"][0] != "S":
                valid = False
                break
            elif answer[require]["quote"].count(" ") > 0:
                valid = False
                break
            else:
                valid = True
                ind = answer[require]["quote"]
                answer[require]["quote"] = dict_paper_text[ind]
        if valid:
            output = answer
            return output
        


if __name__ == "__main__":
    paper = "[S1] Cameras fail in fog.\n[S2] We test a LiDAR detector on 300 foggy scenes.\n[S3] It finds 20% more cars."
    print(extract(paper))
