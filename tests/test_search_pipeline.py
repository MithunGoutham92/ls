from llm.search import build_queries
from arxiv_api import search_arxiv, filter_papers


QUESTIONS = [
    "How do rain, fog and snow affect computer vision systems for driving?",
    "How can 3D printing improve textile materials?",
    "How do large language models summarize scientific papers?",
    "How can knitted sensors be used in wearable devices?",
    "How does reinforcement learning improve robotic manipulation?"
]

import time 

def main():
    for i, question in enumerate(QUESTIONS, start=1):
        print("=" * 80)
        print(f"Question {i}")
        print(question)

        queries = build_queries(question)

        print("\nGenerated Queries:")
        for q in queries:
            print(" •", q)

        papers = search_arxiv(queries, max_results=5)

        print(f"\nRetrieved {len(papers)} papers")

        filtered = filter_papers(papers, queries)

        time.sleep(3)

        print(f"Filtered {len(filtered)} papers")

        print("\nTop 5 papers:")

        for paper in filtered[:5]:
            print(f"- {paper['title']}")
            print(f"  score={paper['relevance_score']}")
            print()
        

if __name__ == "__main__":
    main()