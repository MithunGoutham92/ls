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
RULES for "explanation"
- Three to five short sentences, UNDER 100 WORDS in total, in plain words the audience already knows.
- First say what problem the paper is about. Then say what the paper did or found.
- Spell out every acronym in full, and say in one plain sentence what the term means. YOU MAY ADD a short definition even if the paper does not give one.
- DO NOT add facts, numbers, causes, or results about this paper that are not in the text.
- AVOID words like "generalize", "zero-shot", and "agentic" unless you EXPLAIN them.
- For each key term, write one sentence in the form 'A [term] is ...'. Put these definitions before you describe the paper.
 
RULES for "quote"
- Choose the single sentence from the paper that your explanation leans on most.
- Copy it word for word: same words, same order, same punctuation. Do not fix or shorten it.
- Leave out the [S1]-style tag. Copy only the sentence itself.
- Exactly one sentence.
        """
#"""TODO: the labels, rules and facts the LLM needs."""
 
examples = """
Paper:
[S1] Convolutional neural networks (CNNs) detect tumors in scans, but they need thousands of labeled images.
[S2] We pretrain on unlabeled scans, which cuts the labeling needed by 80%.
Audience: a high school student
Output:
{"explanation": "A CNN is a computer program that learns to spot patterns in pictures. Doctors can use CNNs to find tumors in scans, but teaching one normally takes thousands of scans that experts have labeled by hand, which is slow. The researchers first let the program practice on scans with no labels, and this cut the labeling work by 80%.", "quote": "We pretrain on unlabeled scans, which cuts the labeling needed by 80%."}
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
        if (isinstance(explanation, str) and explanation.strip()
            and 10 <= len(explanation.split()) <= 100
            and isinstance(quote, str) and quote.strip()
            and quote in paper_text):
            return answer
    raise ValueError("No valid explanation after three attempts.")
   
 
 
 
 
if __name__ == "__main__":
    paper1 = "[S1] Vision-language-action (VLA) models have advanced robotic manipulation, but their zero-shot generalization in new tasks and environments remains limited, and their reliance on specialized training keeps them from benefiting directly from rapidly advancing general-purpose vision-language models (VLMs). \n[S2]  In parallel, recent agentic robotic systems leverage VLMs for high-level reasoning or coding agents for robot control, but often depend on extensive external models and tools, introducing additional complexity and cost."
    print(explain(paper1, "a high school student"))
 
 
### "[S1] Vision-language-action (VLA) models have advanced robotic manipulation, but their zero-shot generalization in new tasks and environments remains limited, and their reliance on specialized training keeps them from benefiting directly from rapidly advancing general-purpose vision-language models (VLMs). \n[S2]  In parallel, recent agentic robotic systems leverage VLMs for high-level reasoning or coding agents for robot control, but often depend on extensive external models and tools, introducing additional complexity and cost."
# RESULT: {'explanation': 'Vision-language-action (VLA) models have a hard time working in new environments without extra training. This limits their ability to generalize and make decisions on their own.', 'quote': 'Vision-language-action (VLA) models have advanced robotic manipulation, but their zero-shot generalization in new tasks and environments remains limited, and their reliance on specialized training keeps them from benefiting directly from rapidly advancing general-purpose vision-language models (VLMs).'}