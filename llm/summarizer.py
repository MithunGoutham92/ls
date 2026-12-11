"""LS.3 Summarizer: writes a three-point summary of a paper. Each point names the sentence it comes from.

Function: summarize(paper_text)

Input:
    paper_text (str): the paper's abstract, one numbered sentence per line ([S1], [S2], ...).

Output (str): three lines, each "- point [S#]", where S# is a sentence of the paper that backs up the point.
    Sample: "- Cameras fail in fog. [S1]\n- The paper tests a LiDAR detector. [S2]\n- It finds 20% more cars. [S3]"

Raises ValueError if the LLM's answer can't be used.
Test it: python3 llm/summarizer.py      Score it: python3 score.py summarizer
"""
import ollama

if __package__:
    from .utils import read_json
else:
    from utils import read_json

instruction = """
You summarize academic papers in exactly three points.
Each point must only restate what its cited sentence says. Do not add comparisons (such as 'better than before' or 'outperforms others') unless the sentence states them.
Each point must:
- state one key idea from the paper in your own words (one short sentence, under 25 words)
- be supported by one specific sentence from the paper, cited by its label (such as S2)
Cover the most important parts of the paper: usually the problem, the method, and the main result or conclusion.
Do not add facts that are not in the paper. Do not copy sentences word for word.
"""

context = """
You will be given a paper's abstract. Each sentence starts with a label in square brackets: [S1], [S2], [S3], and so on.
Only cite labels that appear in the paper. Each point should cite the single sentence that best supports it.
Use three different sentences for the three points.
"""

examples = """
Example 1:
Paper:
[S1] We introduce Adam, an algorithm for first-order gradient-based optimization of stochastic objective functions, based on adaptive estimates of lower-order moments.
[S2] The method is straightforward to implement, is computationally efficient, has little memory requirements, is invariant to diagonal rescaling of the gradients, and is well suited for problems that are large in terms of data and/or parameters.
[S3] The method is also appropriate for non-stationary objectives and problems with very noisy and/or sparse gradients.
[S4] The hyper-parameters have intuitive interpretations and typically require little tuning.
[S5] Some connections to related algorithms, on which Adam was inspired, are discussed.
[S6] We also analyze the theoretical convergence properties of the algorithm and provide a regret bound on the convergence rate that is comparable to the best known results under the online convex optimization framework.
[S7] Empirical results demonstrate that Adam works well in practice and compares favorably to other stochastic optimization methods.
[S8] Finally, we discuss AdaMax, a variant of Adam based on the infinity norm.
Output:
{"points": [
  {"text": "Adam is a new optimization method that adapts its updates using running estimates of the gradient's moments.", "sentence": "S1"},
  {"text": "The authors prove a convergence guarantee that matches the best known results for online convex optimization.", "sentence": "S6"},
  {"text": "In experiments, Adam works well and compares favorably with other stochastic optimizers.", "sentence": "S7"}
]}

Example 2:
Paper:
[S1] The ability to detect objects regardless of image distortions or weather conditions is crucial for real-world applications of deep learning like autonomous driving.
[S2] We here provide an easy-to-use benchmark to assess how object detection models perform when image quality degrades.
[S3] The three resulting benchmark datasets, termed Pascal-C, Coco-C and Cityscapes-C, contain a large variety of image corruptions.
[S4] We show that a range of standard object detection models suffer a severe performance loss on corrupted images (down to 30-60% of the original performance).
[S5] However, a simple data augmentation trick - stylizing the training images - leads to a substantial increase in robustness across corruption type, severity and dataset.
[S6] We envision our comprehensive benchmark to track future progress towards building robust object detection models.
[S7] Benchmark, code and data are publicly available.
Output:
{"points": [
  {"text": "The paper introduces three benchmark datasets that test object detectors on corrupted images.", "sentence": "S3"},
  {"text": "Standard detectors keep only 30-60% of their original performance on corrupted images.", "sentence": "S4"},
  {"text": "Training on stylized images makes detectors much more robust to many kinds of corruption.", "sentence": "S5"}
]}

Example 3:
Paper:
[S1] There is large consent that successful training of deep networks requires many thousand annotated training samples.
[S2] In this paper, we present a network and training strategy that relies on the strong use of data augmentation to use the available annotated samples more efficiently.
[S3] The architecture consists of a contracting path to capture context and a symmetric expanding path that enables precise localization.
[S4] We show that such a network can be trained end-to-end from very few images and outperforms the prior best method (a sliding-window convolutional network) on the ISBI challenge for segmentation of neuronal structures in electron microscopic stacks.
[S5] Using the same network trained on transmitted light microscopy images (phase contrast and DIC) we won the ISBI cell tracking challenge 2015 in these categories by a large margin.
[S6] Moreover, the network is fast.
[S7] Segmentation of a 512x512 image takes less than a second on a recent GPU.
[S8] The full implementation (based on Caffe) and the trained networks are available at this http URL .
Output:
{"points": [
  {"text": "The network has a contracting path that captures context and a matching expanding path for precise localization.", "sentence": "S3"},
  {"text": "Trained on very few images, it beats the previous best method on the ISBI neuron segmentation challenge.", "sentence": "S4"},
  {"text": "It is fast, segmenting a 512x512 image in under a second on a GPU.", "sentence": "S7"}
]}

Example 4:
Paper:
[S1] We propose the Gaussian Error Linear Unit (GELU), a high-performing neural network activation function.
[S2] The GELU activation function is xΦ(x), where Φ(x) the standard Gaussian cumulative distribution function.
[S3] The GELU nonlinearity weights inputs by their value, rather than gates inputs by their sign as in ReLUs (x1_{x>0}).
[S4] We perform an empirical evaluation of the GELU nonlinearity against the ReLU and ELU activations and find performance improvements across all considered computer vision, natural language processing, and speech tasks.
Output:
{"points": [
  {"text": "The paper proposes GELU, a new activation function for neural networks.", "sentence": "S1"},
  {"text": "Unlike ReLU, which passes or blocks an input based on its sign, GELU weights each input by its value.", "sentence": "S3"},
  {"text": "GELU outperformed ReLU and ELU on every vision, language and speech task tested.", "sentence": "S4"}
]}
"""

output_format = """
Respond with only a JSON object, with no other text before or after it. Use exactly this shape:
{"points": [
  {"text": "<first point>", "sentence": "S#"},
  {"text": "<second point>", "sentence": "S#"},
  {"text": "<third point>", "sentence": "S#"}
]}
The "sentence" value is the label without brackets, such as "S2".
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


def check_points(result, paper_text):
    """Raise ValueError if the LLM's answer isn't three valid points."""
    if not isinstance(result, list) or len(result) != 3:
        raise ValueError("The LLM's answer must be a list of three points.")
    for point in result:
        if not isinstance(point, dict) or "text" not in point or "sentence" not in point:
            raise ValueError("Each point must be a dict with 'text' and 'sentence' keys.")
        if f"[{point['sentence'].strip('[]')}]" not in paper_text:
            raise ValueError(f"The sentence number {point['sentence']} is not in the paper text.")
    sentences = [point["sentence"].strip('[]') for point in result]
    if len(set(sentences)) != 3:
        raise ValueError("The three points must cite three different sentences.")
    
def summarize(paper_text):

    prompt = build_prompt(paper_text)
    last_error = None

    for attempt in range(3):
        # temperature 0 and a fixed seed give the same summary on every run. The seed
        # changes per attempt so that a retry does not repeat the same rejected answer.
        output = ollama.generate(model="llama3.2", prompt=prompt, format="json",
                                    options={"num_predict": 500, "temperature": 0,
                                             "seed": 42 + attempt})
        try:
            result = read_json(output["response"]).get("points")
            check_points(result, paper_text)
        except ValueError as error:
            last_error = error
            continue  # bad answer, so ask again

        # Only reached when the checks pass
        return "\n".join(f"- {point['text']} [{point['sentence'].strip('[]')}]" for point in result)

    raise ValueError(f"No valid answer after 3 tries. Last problem: {last_error}")


if __name__ == "__main__":
    paper = "[S1] Cameras fail in fog.\n[S2] We test a LiDAR detector on 300 foggy scenes.\n[S3] It finds 20% more cars."
    print(summarize(paper))
