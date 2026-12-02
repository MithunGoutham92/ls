
"""LS.5 Search: turns the research question into short search queries.

Function: build_queries(research_question)

Input:
    research_question (str): the question the review is about.

Output:
    A list of three to five short search queries.

Raises ValueError if the LLM's answer can't be used.
"""

import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json


instruction = """You are an academic literature search assistant.
Turn the research question into 3 to 5 useful search queries
for finding relevant research papers on arXiv.

Do not answer the research question.
Only generate search queries."""


context = """The research topic concerns how rain, fog, and snow
affect computer-vision and sensor-perception systems for driving.

The goal is to find papers about driving perception under
adverse weather conditions.

Rules:
1. Generate exactly 5 different search queries.
2. Each query must contain 2 to 4 words.
3. Each query must contain one weather word:
   rain, rainy, rainfall, fog, foggy, snow, or snowy.
4. Each query must contain one or two driving, vision,
   perception, or sensor-related words.
5. Cover rain, fog, and snow across the five queries.
6. Use a mixture of broad and specific combinations.
7. Include common terms such as driving, camera, vision,
   vehicle, and detection.
8. Also include technical terms such as lidar and fusion.
9. Prefer words likely to appear in paper titles or abstracts.
10. Do not make every query overly specific.
11. Avoid weather forecasting, atmospheric science,
    radio communication, and unrelated applications.
12. Do not use punctuation, Boolean operators, or sentences.
13. Do not repeat queries."""


examples = """Research question:
How do rain, fog and snow affect computer-vision systems for driving?

Output:
{
  "queries": [
    "rain driving camera",
    "fog autonomous vision",
    "snow vehicle detection",
    "rain lidar detection",
    "fog sensor fusion"
  ]
}"""


output_format = """Return only valid JSON with exactly one key named "queries".
The value must be a list of exactly 5 strings.

Each query must contain 2 to 4 words.
Each query must contain one weather word and one or two
driving, vision, perception, or sensor-related words.

Use a mixture of broad and specific queries.

Required format:
{
  "queries": [
    "rain driving camera",
    "fog autonomous vision",
    "snow vehicle detection",
    "rain lidar detection",
    "fog sensor fusion"
  ]
}"""


def build_prompt(research_question):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Question: {research_question}
Output:</query>"""
    return prompt


def build_queries(research_question):
    prompt = build_prompt(research_question)

    weather_words = {
        "rain", "rainy", "rainfall",
        "fog", "foggy",
        "snow", "snowy"
    }

    domain_words = {
        "driving", "autonomous", "vehicle", "vehicles",
        "camera", "vision", "detection", "perception",
        "lidar", "radar", "fusion", "object",
        "multimodal", "semantic", "sensor", "sensors",
        "3d", "segmentation"
    }

    for attempt in range(3):
        output = ollama.generate(
            model="llama3.2",
            prompt=prompt,
            format="json",
            options={"num_predict": 500}
        )

        answer = read_json(output.response)

        if isinstance(answer, dict):
            queries = answer.get("queries")

            if isinstance(queries, list) and len(queries) == 5:
                valid_queries = True
                cleaned_queries = []

                for query in queries:
                    if not isinstance(query, str) or not query.strip():
                        valid_queries = False
                        break

                    query = " ".join(
                        query.lower().strip().split()
                    )
                    words = query.split()

                    # Each query must contain 2 to 4 words.
                    if not 2 <= len(words) <= 4:
                        valid_queries = False
                        break

                    # Each query must contain a weather word.
                    if not set(words) & weather_words:
                        valid_queries = False
                        break

                    # Each query must contain one or two domain words.
                    query_domain = set(words) & domain_words

                    if not 1 <= len(query_domain) <= 2:
                        valid_queries = False
                        break

                    # Do not allow duplicate queries.
                    if query in cleaned_queries:
                        valid_queries = False
                        break

                    cleaned_queries.append(query)

                if valid_queries:
                    return cleaned_queries

        prompt += """
Your previous response was invalid.
Generate exactly 5 different queries.
Each query must contain 2 to 4 words.
Each query must contain a weather word and one or two
driving, vision, perception, or sensor-related words.
Cover rain, fog, and snow.
Return only valid JSON.
"""

    raise ValueError(
        "Could not generate valid search queries after 3 attempts"
    )


if __name__ == "__main__":
    question = input("Research question: ")
    print(build_queries(question))
