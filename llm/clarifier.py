"""Clarify a research question using the local Ollama llama3.2 model."""

import json

import ollama

MODEL = "llama3.2"
MAX_ATTEMPTS = 3


def _build_prompt(question):
    """Build instructions for clarifying a research question."""
    return f'''You help prepare research questions for literature searches.

    Return only one valid JSON object with exactly these keys:
    - "is_clear": true or false
    - "clarified_question": one clear research question, 5 to 40 words, ending in ?
    - "note": one sentence explaining what was unclear and changed; use an empty string if the original question was clear
    - "criteria": one or two sentences explaining which papers to include and exclude

    Rules:
    - Remove filler words such as "umm", "like", and "you know" before judging clarity.
    - Filler words alone do not make a question unclear.
    - A question is clear when it identifies the subject and what the researcher wants to know.
    - Do not call a question unclear just because it could be more specific.
    - If the question is clear after removing filler words, set "is_clear" to true and "note" to an empty string.
    - Set "is_clear" to false only when important information is missing, such as the topic or what the researcher wants to find out.
    - If the question is clear, preserve its meaning. Do not add topics, methods, populations, or limits the researcher did not mention.
    - If it is unclear, suggest the narrowest reasonable clearer version without inventing details. Explain the ambiguity in "note".
    - Do not answer the research question.
    - Make the criteria specific to the question. Include papers whose abstracts address the question; exclude papers that merely share a keyword.
    - Polite phrases such as "could you tell me" and filler words such as "hummm" do not make a question unclear. Remove them before judging clarity.
    - Judge only whether the research topic and what the user wants to know are understandable; do not judge whether the question sounds like a practical advice request.
    - Do not claim that you added or changed information unless it was absent from the original question.
    - Clarity means only that the topic and the requested information are understandable. It does not mean the question must be narrow, academic, or ready for a specific experiment.
    - Do not ask for details such as vehicle type, driver's role, location, or desired outcome unless the original question is impossible to understand without them.
    - The question "Could you plz tell me hummmm... how can I drive a car in a snowy mountain?" is clear after removing polite phrases and filler words. Its clarified question must be "How can I drive a car in a snowy mountain?", is_clear must be true, and note must be an empty string.
    - Preserve the original question's intent and question type.
    - Do not change a "how" question into a "whether/does" question, or change the relationship being asked about.
    - Example: "How does urban green space affect stress levels?" must stay a "How" question, not become "Does urban green space affect stress levels?"

    Example:
    Input: "Umm, so like, how do self-driving cars detect pedestrians in heavy rain?"
    Output: {{"is_clear": true, "clarified_question": "How do self-driving cars detect pedestrians in heavy rain?", "note": "", "criteria": "Include papers about pedestrian detection by self-driving cars in heavy rain. Exclude papers that only mention these topics without studying pedestrian detection in that context."}}

    Now clarify this research question. Return only the JSON object, with no markdown:
    {question}
    '''


def _validate_result(result):
    """Check and normalize the model's JSON response."""
    required = {"is_clear", "clarified_question", "note", "criteria"}
    if not isinstance(result, dict) or set(result) != required:
        raise ValueError("The response must be a JSON object with the required keys only.")

    if type(result["is_clear"]) is not bool:
        raise ValueError("is_clear must be a boolean.")

    for key in ("clarified_question", "note", "criteria"):
        if not isinstance(result[key], str):
            raise ValueError(f"{key} must be text.")
        result[key] = result[key].strip()

    words = result["clarified_question"].split()
    if not 5 <= len(words) <= 40 or not result["clarified_question"].endswith("?"):
        raise ValueError("clarified_question must be 5 to 40 words and end with a question mark.")
    if not result["criteria"]:
        raise ValueError("criteria must not be empty.")
    if result["is_clear"] and result["note"]:
        raise ValueError("note must be empty when the original question is clear.")
    if not result["is_clear"] and not result["note"]:
        raise ValueError("note must explain what was unclear.")

    return result


def clarify_question(question):
    """Return clarification fields, or raise ValueError after three failed attempts."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string.")

    prompt = _build_prompt(question.strip())
    last_error = None

    for _ in range(MAX_ATTEMPTS):
        try:
            response = ollama.generate(
                model=MODEL,
                prompt=prompt,
                format="json",
                options={"temperature": 0},
            )
            result = json.loads(response["response"])
            return _validate_result(result)
        except Exception as error:
            # Retry malformed model output and Ollama request failures alike.
            last_error = error
            prompt += (
                "\nYour previous attempt failed. Return a corrected JSON object "
                "that follows every instruction exactly."
            )

    raise ValueError(
        f"Could not get a valid clarification after {MAX_ATTEMPTS} attempts: {last_error}"
    ) from last_error