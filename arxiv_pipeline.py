
from llm.search import build_queries
from arxiv_api import search_arxiv, filter_papers


def run_arxiv_pipeline(research_question):
    # Step 1: Generate queries
    queries = build_queries(research_question)
    print("\nGenerated Queries:", queries)

    # Step 2: Search arXiv
    papers = search_arxiv(queries)
    print(f"\nFound {len(papers)} papers.")

    # Step 3: Filter papers
    filtered_papers = filter_papers(
        papers,
        queries,
        min_score=6
    )
    print(f"After filtering: {len(filtered_papers)} papers.")

    # Step 4: Display results
    for i, paper in enumerate(filtered_papers[:10], start=1):
        print(f"\n{i}. {paper['title']}")
        print("Score:", paper["relevance_score"])
        print("Published:", paper["published"])
        print("URL:", paper["url"])
        print("-" * 50)

    return filtered_papers
