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


context = """Definitions — classify information by its actual role in the paper.

task:
The research problem, question, or objective addressed by the paper.

data:
The empirical material used, collected, introduced, or evaluated in the study.
This includes datasets, benchmarks, corpora, cohorts, experimental samples,
demonstrations, trajectories, simulations, and measured observations.

Do NOT classify hardware, sensors, instruments, robot platforms, grippers,
algorithms, model architectures, embeddings, or reported performance metrics
as data. A benchmark or dataset introduced by the paper can itself be a
contribution and should be identified as data.

method:
The main proposed technical or analytical approach, including algorithms,
models, frameworks, experimental designs, or statistical methods.
For benchmark, dataset, survey, and theoretical papers, describe their
actual primary contribution rather than mistaking an evaluated baseline
for the paper's own contribution.

results:
The findings reported by the paper, including numerical performance,
comparisons, observed effects, and theoretical conclusions.
Do not confuse experimental inputs with experimental outcomes.

Important distinctions:
1. Data is not hardware.
2. Data is not a performance result.
3. A baseline is not automatically the proposed method.
4. A paper's application domain is not necessarily its research task.
5. A benchmark introduced by a paper may be part of its contribution.

Rules:
1. Use only information explicitly supported by the current paper.
2. Identify the actual research contribution before extracting each field.
3. Choose the sentence that most directly supports each value.
4. If one sentence supports multiple fields, it may be cited for each.
5. If information is absent, use "Not specified in abstract".
6. Never invent datasets, methods, findings, or numerical claims.
7. Keep each value concise, preferably fewer than 15 words.
8. Do not assume any particular academic discipline.

9. Every detail in a value must be supported by its selected quote.
   Do not combine information from multiple sentences when one
   sentence ID is required.

10. An experimental instrument, robot, device, or platform is not
    a dataset. Identify the actual dataset or benchmark separately.

11. Describe a proposed method by its actual approach or contribution.
    Do not merely repeat the name of a model, system, or benchmark.
    For benchmark papers, describe benchmark design or construction
    as the method when appropriate.

12. Evidence must directly support the entire value, not merely
    discuss the same general topic.

13. Every specific entity, dataset, benchmark, method, or result
    mentioned in a value must be supported by its selected sentence.

14. If one sentence does not support every detail in a proposed value,
    simplify the value until all details are supported by that sentence.

15. For data, prefer the sentence that explicitly introduces or
    identifies the dataset, benchmark, cohort, sample, or demonstration.
    Do not select a general motivation or results sentence when a
    more direct data sentence exists.

16. Never infer experimental hardware, datasets, or methods from
    external knowledge. Use only the current abstract.

17. Before declaring data as "Not specified in abstract",
    inspect every sentence for named datasets, benchmarks,
    corpora, cohorts, and evaluation collections.

18. A dataset may be mentioned in the same sentence as
    experimental results. Extract the dataset as Data and
    the performance finding as Results. The same sentence
    ID may support both fields.

19. The quote field must ALWAYS contain a valid sentence ID
    from the current paper, such as "S6".
    Never use explanatory text such as "Not specified in
    abstract" as a quote.

20. If data is genuinely absent, use the value
    "Not specified in abstract", but still select the
    closest relevant existing sentence ID."""


examples = """Example 1 — Robotics: Data vs Hardware

Input:
[S1] We build a mobile robot with compliant grippers.
[S2] We collect 1,200 human demonstrations across 15 manipulation tasks.
[S3] We propose a vision-language policy trained on these demonstrations.
[S4] The policy achieves 82% task success.

Output:
{
  "task": {
    "value": "General-purpose robot manipulation",
    "quote": "S1"
  },
  "data": {
    "value": "1,200 human demonstrations across 15 tasks",
    "quote": "S2"
  },
  "method": {
    "value": "Vision-language policy",
    "quote": "S3"
  },
  "results": {
    "value": "82% task success",
    "quote": "S4"
  }
}

Example 2 — Benchmark: Proposed Contribution vs Baseline

Input:
[S1] We introduce CALVIN, an open-source simulated benchmark for long-horizon language-conditioned robot manipulation.
[S2] The benchmark contains multiple environments and language-specified manipulation tasks.
[S3] We evaluate a baseline based on multi-context imitation learning.
[S4] The baseline performs poorly on several long-horizon tasks.

Output:
{
  "task": {
    "value": "Long-horizon language-conditioned robot manipulation",
    "quote": "S1"
  },
  "data": {
    "value": "CALVIN simulated benchmark and its task environments",
    "quote": "S2"
  },
  "method": {
    "value": "Benchmark construction and task design",
    "quote": "S1"
  },
  "results": {
    "value": "The evaluated baseline performs poorly on several tasks",
    "quote": "S4"
  }
}

Example 3 — Economics: Intervention vs Outcome

Input:
[S1] We investigate how minimum wage increases affect employment among low-wage workers.
[S2] We use administrative payroll records from several regions.
[S3] We apply a difference-in-differences research design.
[S4] Employment increases among some groups but decreases among others.

Output:
{
  "task": {
    "value": "Estimate minimum wage effects on low-wage employment",
    "quote": "S1"
  },
  "data": {
    "value": "Administrative payroll records from several regions",
    "quote": "S2"
  },
  "method": {
    "value": "Difference-in-differences research design",
    "quote": "S3"
  },
  "results": {
    "value": "Employment effects differ across groups",
    "quote": "S4"
  }
}

For every real paper, use its own abstract.
These examples illustrate general distinctions, not fixed domain rules.


Example 4 — Research paper without a specified dataset

Input:
[S1] We introduce a new algorithm for stochastic optimization.
[S2] The algorithm uses adaptive estimates of gradient moments.
[S3] We establish theoretical convergence properties under an online optimization framework.
[S4] Empirical results demonstrate favorable performance compared with previous methods.

Output:
{
    "task": {
        "value": "Stochastic optimization",
        "quote": "S1"
    },
    "data": {
        "value": "Not specified in abstract",
        "quote": "S4"
    },
    "method": {
        "value": "Adaptive gradient moment estimation",
        "quote": "S2"
    },
    "results": {
        "value": "Favorable empirical performance and theoretical convergence",
        "quote": "S3"
    }
}"""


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
