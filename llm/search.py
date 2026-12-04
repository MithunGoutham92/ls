"""LS.5 Search: turns the research question into short search queries.

Function: build_queries(research_question)

Input:
    research_question (str): the question the review is about.
    Sample: "How do rain, fog and snow affect computer-vision systems for driving?"

Output (list of str): three to five queries. Each query is two to four words, and a paper matches the
    query only if it has every word. Use one weather word and one or two driving or vision words.
    Sample: ["fog driving camera", "snow lidar detection", "rain autonomous perception"]

Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/search.py      Score it: python3 score.py search
"""
import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

instruction = """
You are an academic literature search assistant.

Generate search queries that maximize recall while remaining relevant.

Remember that every word in one query is combined with AND.

Therefore:

- avoid putting too many concepts into one query;
- generate complementary queries;
- each query should represent one useful search strategy.
"""

context =  """
Your task is to generate 3 to 5 complementary search queries for academic literature search.

Important:

- Each query must contain 2 to 4 words.
- Each query should focus on ONE aspect of the research question.
- Do not put every condition into one query because every word is matched with AND.
- Generate complementary queries rather than similar ones.
- Identify the research object, application, and task.
- Prefer concise queries.
- Most queries should contain only two or three words.
- Only include an additional word if it substantially improves specificity.
- Avoid combining multiple technical synonyms into the same query.
- Include useful terminology variations when appropriate.
- Avoid overly generic queries.
- Avoid overly restrictive queries.
- Do not introduce concepts that are not supported by the research question.
- The queries should work for arbitrary research questions, not just this example.
"""
examples = """Example input:
How do rain, fog and snow affect computer-vision systems for driving?

Example output:
{
  "queries": [
    "fog driving camera",
    "snow lidar detection",
    "rain autonomous perception"
  ]
}
Notice that each query focuses on a different combination of concepts instead of combining all conditions.
"""

output_format =  """Return ONLY valid JSON.

{
  "queries": [
    "query one",
    "query two",
    "query three"
  ]
}
"""



def build_prompt(research_question):
    prompt = f"""<instruction>{instruction}</instruction>
<context>{context}</context>
<examples>{examples}</examples>
<output_format>{output_format}</output_format>
<query>Question: {research_question}
Output:</query>"""
    return prompt


def build_queries(research_question):
    # TODO: write this function. The docstring at the top of this file is the contract.
    # 1. build_prompt(research_question), call
    prompt = build_prompt(research_question)
    #    ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500}),
    #    and read the answer with read_json. The LLM must answer in JSON, so ask for one key, queries,
    #    with a list of short queries.
    for _ in range(3):
        response = ollama.generate(model="llama3.2", prompt=prompt, format="json", options={"num_predict": 500})
        queries = read_json(response["response"])
        if ("queries" in queries and isinstance(queries["queries"], list)
        and 3 <= len(queries["queries"]) <= 5
        and all(isinstance(q, str) and q.strip() for q in queries["queries"])):
            return queries["queries"]
    raise ValueError("Invalid response from LLM")
    # 2. Check it: at least three queries, each a string that is not empty. Ask again (up to 3 tries)
    #    if not, then raise ValueError.
    # 3. Return the list (not a dict), with at most five queries.
    raise NotImplementedError("build_queries is not written yet")


if __name__ == "__main__":
    question = input("Research question: ")
    print(build_queries(question))
