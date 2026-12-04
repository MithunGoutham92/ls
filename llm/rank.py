"""LS.2 Rank: take essays as input to LLM and let LLM grades on relevance of essays and topic.

Function: rank(paper_text)

Features: --- Single-aspect grading: Evaluates papers based on a specified aspect and generates a numerical grade with an explanation.
          --- Multiple-aspect grading: Evaluates papers across multiple aspects and calculates an average grade.
          --- Response validation: Validates LLM-generated responses and retries up to three times if necessary.
          --- Paper ranking: Sorts papers by their overall grades in descending order.

Modular design: Allows users to customize research questions and grading aspects while reusing existing functions.

Input:
    --- paper_list: list of the paper's abstracts, details and other aspects you want to grading. 
        Please be in the format leke this:
        example = [
                    {
                    "id": 1,
                    "source": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    "title": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx,
                    "paper_text": "[S1] xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
                    },
                    {
                    "id": 2,
                    "source": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    "title": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    "paper_text": "[S1] xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    },
                    {
                    "id": 3,
                    "source": "arXiv:2607.07290v2 (https://arxiv.org/abs/2607.07290v2), primary category physics.ao-ph. arXiv metadata is CC0.",
                    "title": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    "paper_text": "[S1] xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
                    "details" : "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
                    "summary" : "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
                    }
                ]
    --- Question: The research question you want to ask.
    --- Grading_Aspects: A list containing all the aspects you want to grade the essay. 
        Please be in the format leke this:
        ["details", "summary", "keywords"]

Output (dict): A dict of paper number and grades sorted from highest to lowest
               The format looks like this:
               {2: {'title': {'grade': 1,
                    'reason': 'The paper focuses on stereo ranging for autonomous '
                         'driving, which is a related but different research '
                         'objective from driving in foggy days.'},
                    'paper_text': {'grade': 95,
                                'reason': 'The paper presents a comprehensive stereo '
                                        'ranging system that integrates three depth '
                                        'estimation approaches, including object-centric '
                                        'Census based template matching, which directly '
                                        'addresses the research question of how to drive '
                                        'in foggy days by improving accurate depth '
                                        'estimation for autonomous vehicle perception '
                                        'systems.'},
                    'mean_grade': 48.0},
                3: {'title': {'grade': 1,
                            'reason': 'The paper text is completely unrelated to the '
                                        'research question of driving in foggy days.'},
                    'paper_text': {'grade': 29,
                                    'reason': 'The paper focuses on applying a technique for '
                                            'image resolution enhancement to meteorological '
                                            'data, which is not directly related to driving '
                                            'in foggy days.'},
                    'mean_grade': 15.0},

IMPORTANT: HOW TO USE IT:
--- Grade in your specific aspect: grade_papers(question:str, paper_list:list, Grading_Aspect:str)      
--- Grade in multiple aspects: grade_multiple_aspects(question:str, paper_list:list, Grading_Aspects:list)
--- Rank in grades: rank_papers(grades_dict : dict), Remember to change the default index inthis function if you do not want to rank according to mean_grades
--- Example:
example_question = "How to drive in foggy days"
Grading_Aspects = ["title", "paper_text"]
result = grade_multiple_aspects(example_question, example, Grading_Aspects)
final = rank_papers(result)
# pprint.pprint(result)
pprint.pprint(final, sort_dicts=False)
"""

import ollama
import re
import schema
import pprint

if __package__:
    from .utils import read_json
else:
    from utils import read_json

############# LLM Prompt For Ranking #############

instruction = """You are an academic research assistant.
                Evaluate the relevance of the given paper to the research question.

                Rules:
                1. Evaluate relevance based only on the provided paper text.
                2. Do not use information from your trained memory.
                3. Consider the research objective, methods, data, and results.
                4. Do not assign high scores based solely on matching keywords.
                5. Evaluate relevance, not the quality of the paper.
                6. Return only one integer between 0 and 100.
                7. Do not return any explanation, JSON object, or additional text.
                """

context = """You are given a research question and the abstract of a research paper. 
            Evaluate the relevance based only on the provided abstract, not your trained memory.
            Consider the research objective, methods, data, and results.
            Do not grade a paper based solely on matching keywords
            """

definitions = """Relevance is measured from 0 to 100.
                90-100: Directly addresses the research question.
                70-89: Highly relevant but does not address every aspect.
                50-69: Partially relevant or provides useful methods.
                30-49: Related topic but different research objective.
                1-29: Very limited relevance.
                0: Completely irrelevant.
                """

output_format = """Return a valid JSON object containing the following two fields:
                - "grade": An integer between 0 and 100 representing the relevance of
                the paper to the research question.
                - "reason": A concise and specific explanation justifying the assigned
                grade, based solely on the provided paper text.

                The reason must explain how the paper's research objectives, methods,
                or findings relate to the research question.

                Return only the JSON object without any additional text or Markdown.
                Do not include information that is not supported by the paper text.

                Example:
                {"grade": 84, "reason": "The experimental methods directly address the
                research question, although the findings cover only part of its scope."}
                """

def build_prompt(question, paper_text):
    prompt = f"""<instruction>{instruction}</instruction>
                <context>{context}</context>
                <definitions>{definitions}</definitions>
                <output_format>{output_format}</output_format>
                <query>: Do the following paper text meet the research question?
                RESEARCH QUESTION: {question}
                PAPER TEXT: {paper_text}
                Output:</query>
                """
    return prompt

# prompt = build_prompt("Math", "Matrix")
# print(prompt)

schema = {
    "type": "object",
    "properties" : {
        "grade" : {"type":"integer"},
        "reason" : {"type":"string"}
    },
    "required" : ["grade", "reason"]
}

############# Grading Parts #############

def grade_papers(question:str, paper_list:list, Grading_Aspect:str) -> dict:

    grades = {}
    for index in range(len(paper_list)):
        paper_text = paper_list[index][Grading_Aspect]
        prompt = build_prompt(question, paper_text)
        grade_single = {}
        for i in range(1, 4):
            result = ollama.generate(model='llama3.2', prompt=prompt, format=schema)
            # print(result)
            answer = read_json(result["response"])
            try:
                if type(answer["grade"]) == int and type(answer["reason"]) == str:
                    grade_single["grade"] = answer["grade"]
                    grade_single["reason"] = answer["reason"]

                    grades[index + 1] = grade_single
                    break
            except Exception as e:
                continue
        else:
            print(f"Paper {index + 1} is not able to be graded this time")    
    return grades

def rank_papers(grades_dict : dict) -> dict:
    sorted_papers = dict(sorted(grades_dict.items(), key = lambda x:x[1]["mean_grade"], reverse=True))
    return sorted_papers

def grade_multiple_aspects(question:str, paper_list:list, Grading_Aspects:list) -> dict :
    all_grades = {}
    for aspect in Grading_Aspects:
        grade = grade_papers(question, paper_list, aspect)
        # Create grades dictionary by ids and aspects, which is all_grades
        for id, result in grade.items():
            if id not in all_grades:
                all_grades[id] = {}
            all_grades[id][aspect] = result
    

    for index in all_grades:
        total = 0
        for aspect in Grading_Aspects:
            total += all_grades[index][aspect]["grade"]
        mean = total / len(Grading_Aspects)
        all_grades[index]["mean_grade"] = mean
    return all_grades
        

############# Below are Examples Ready for Testing #############

example = [
    {
      "id": 1,
      "source": "arXiv:2608.30610v2 (https://arxiv.org/abs/2608.30610v2), primary category physics.ao-ph. arXiv metadata is CC0.",
      "title": "Universal ordinary differential equations and the parameterization of warm-rain processes",
      "paper_text": "[S1] The parameterization of warm-rain formation is a long-standing problem in cloud microphysics because the evolution of bulk cloud variables cannot be derived uniquely from the kinetic collection equation (KCE).\n[S2] Universal ordinary differential equations (UODEs)provide a scientific machine learning framework that combines neural networks with ordinary differential equations and can learn dynamical operators directly from time series.\n[S3] Here, the UODE framework is applied to warm-rain formation by training on trajectories generated with a super-droplet model that approximates the KCE.\n[S4] In contrast to most previous machine-learning approaches, only the prognostic state variables are used for training, without requiring autoconversion or accretion rates as targets.\n[S5] The learned closure accurately reproduces the KCE trajectories within the training domain and, although not explicitly constrained to do so, yields autoconversion and accretion rates that closely resemble those diagnosed from the KCE.\n[S6] Analyzing the learned operator provides new insight into the structure of the widely used Seifert and Beheng (2001) warm-rain parameterization.\n[S7] In particular, it suggests that the empirical suppression of accretion primarily compensates for an overestimation of autoconversion at small rain fractions.\n[S8] Motivated by these findings, a refined analytical formulation is proposed that improves agreement with the KCE while retaining the simplicity of the original parameterization.\n[S9] The results demonstrate that UODEs can serve not only as accurate surrogate models but also as a tool for understanding and improving analytical parameterizations of cloud microphysical processes.",
      "expected": {"decision": "exclude"}
    },
    {
      "id": 2,
      "source": "arXiv:2604.07980v1 (https://arxiv.org/abs/2604.07980v1), primary category cs.CV. arXiv metadata is CC0.",
      "title": "Object-Centric Stereo Ranging for Autonomous Driving: From Dense Disparity to Census-Based Template Matching",
      "paper_text": "[S1] Accurate depth estimation is critical for autonomous driving perception systems, particularly for long range vehicle detection on highways.\n[S2] Traditional dense stereo matching methods such as Block Matching (BM) and Semi Global Matching (SGM) produce per pixel disparity maps but suffer from high computational cost, sensitivity to radiometric differences between stereo cameras, and poor accuracy at long range where disparity values are small.\n[S3] In this report, we present a comprehensive stereo ranging system that integrates three complementary depth estimation approaches: dense BM/SGM disparity, object centric Census based template matching, and monocular geometric priors, within a unified detection ranging tracking pipeline.\n[S4] Our key contribution is a novel object centric Census based template matching algorithm that performs GPU accelerated sparse stereo matching directly within detected bounding boxes, employing a far close divide and conquer strategy, forward backward verification, occlusion aware sampling, and robust multi block aggregation.\n[S5] We further describe an online calibration refinement framework that combines auto rectification offset search, radar stereo voting based disparity correction, and object level radar stereo association for continuous extrinsic drift compensation.\n[S6] The complete system achieves real time performance through asynchronous GPU pipeline design and delivers robust ranging across diverse driving conditions including nighttime, rain, and varying illumination.",
      "expected": {"decision": "include"}
    },
    {
      "id": 3,
      "source": "arXiv:2607.07290v2 (https://arxiv.org/abs/2607.07290v2), primary category physics.ao-ph. arXiv metadata is CC0.",
      "title": "Super-Resolution of Radar/Raingauge-Analyzed Precipitation Using Gaussian Process Regression with a Steering Kernel",
      "paper_text": "[S1] Super-resolution (SR), a technique for estimating a high-resolution (HR) image from a low-resolution image, has been used in meteorology for downscaling and resolution enhancement of observations.\n[S2] SR Gaussian process regression with a steering kernel (SRGP-SK) generates more accurate HR images than the original SR Gaussian process regression (SRGP), but it has not yet been applied to meteorological data.\n[S3] This study applied SRGP-SK to radar/rain gauge-analyzed precipitation for convective and stratiform cases and evaluated the results using the structural similarity index (SSIM) and radially averaged power spectral density (PSD).\n[S4] SRGP-SK achieved SSIM values comparable to those of bicubic interpolation and higher than those of SRGP while reconstructing finer precipitation structures; it recovered variations down to a wavelength of 6 km, compared with 8 km for bicubic interpolation.\n[S5] This difference may correspond to an approximately threefold increase in the number of convective cells.\n[S6] Among the kernel functions compared, the Matern 5/2 kernel yielded the highest geometric mean PSD ratio.\n[S7] Further investigation of this point could identify the statistical scaling characteristics of the precipitation field.\n[S8] This study evaluates only two precipitation cases; examining more cases is necessary before SRGP-SK can be applied more broadly.",
      "expected": {"decision": "exclude"}
    }
]

example_question = "How to drive in foggy days"
Grading_Aspects = ["title", "paper_text"]
result = grade_multiple_aspects(example_question, example, Grading_Aspects)
final = rank_papers(result)
# pprint.pprint(result)
pprint.pprint(final, sort_dicts=False)