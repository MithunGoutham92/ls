"""Whole-corpus bilingual lexical retrieval, independent of LLM reading budgets.

No first-N corpus slice, embedding service, persistent index, or vector database.
Query translation/expansion uses local chat(); scoring scans every eligible source.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import json
import math
import re
import unicodedata

from extraction import chat_json, object_schema

STOP = set("a an the is are was were be been to of for in on and or my me i you user users "
           "what how about with from this that please extract summarize summary memory memories "
           "history information organize tell personal relevant all progress goals problems "
           "整理 提取 总结 我的 相关 信息 记忆 历史 内容 帮我 以及 包括 哪些".split())


def tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    result = []
    for word in re.findall(r"[a-z0-9]+(?:[_.+#/-][a-z0-9]+)*|[\u3400-\u9fff]+", text):
        if re.fullmatch(r"[\u3400-\u9fff]+", word):
            terms = [word] if len(word) <= 4 else []
            terms += [word[i:i + n] for n in (2, 3) for i in range(len(word) - n + 1)]
        else:
            terms = [word]
            terms.extend(re.findall(r"[a-z]{2,}", word) if re.search(r"[_.+#/-]", word) else [])
            if len(word) > 4 and word.endswith("s"):
                terms.append(word[:-1])
        result.extend(t for t in terms if t not in STOP)
    return result


def expand_query(request, model):
    phrases = {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4}
    schema = object_schema({"english_terms": phrases, "chinese_terms": phrases,
                            "broad": {"type": "boolean"}, "language": {"type": "string", "enum": ["English", "Chinese"]}})
    result = chat_json(
        "You create search terms, not answers. Translate the requested subjects into BOTH English and Chinese, "
        "including common synonyms and exact project/technical identifiers. english_terms MUST be English; "
        "chinese_terms MUST contain Chinese translations. Short keyword phrases only. "
        "Never invent subjects absent from the request. broad=true ONLY when the request covers all topics "
        "without a particular subject. Choose output language matching the request. Return JSON.",
        {"request": request}, schema, model, tokens=650, stage="query_expansion")
    queries = [q[:300] for key in ("english_terms", "chinese_terms")
               for q in result.get(key, []) if isinstance(q, str) and q.strip()][:8]
    if not any(re.search(r"[\u3400-\u9fff]", q) for q in queries):
        translated = chat_json("请把检索短语翻译成中文，不要回答问题。保留技术标识符。返回JSON，text字段是中文翻译。",
                              {"phrase": request}, object_schema({"text": {"type": "string"}}), model, tokens=600, stage="query_translation_zh")
        if isinstance(translated.get("text"), str):
            queries.append(translated["text"][:600])
    if not any(re.search(r"[a-z]{3}", q, re.I) for q in queries):
        translated = chat_json("Translate this search request into English. Preserve identifiers. Return JSON with text; do not answer it.",
                              {"phrase": request}, object_schema({"text": {"type": "string"}}), model, tokens=600, stage="query_translation_en")
        if isinstance(translated.get("text"), str):
            queries.append(translated["text"][:600])
    if re.search(r"用英文|英语输出|\bin English\b", request, re.I):
        language = "English"
    elif re.search(r"[\u3400-\u9fff]|\bin Chinese\b", request, re.I):
        language = "Chinese"
    else:
        language = "English"
    return {"queries": list(dict.fromkeys([request] + queries)),
            "broad": result.get("broad") is True,
            "language": language}


def source_data(source):
    return {**source.model_data(), "timestamp": source.message_time}


def encoded_size(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def time_key(source):
    # Ordering preserves reported date precision. Never manufacture an offset.
    return (source.message_time or "", source.source_id)


@dataclass
class Retrieval:
    sources: list
    report: dict


def retrieve(sources, expansion, budget=24000):
    eligible = [s for s in sources if s.role in ("user", "assistant", "saved_memory")]
    query = set(tokens(" ".join(expansion["queries"])))
    counts, lengths, frequency, groups = {}, {}, Counter(), defaultdict(list)
    for source in eligible:  # This loop ALWAYS covers the entire selected corpus.
        text = source.excerpt
        if source.source_type == "saved_memory":
            # Provenance labels are not the subject of the saved context. Do
            # not retrieve every memory just because a query mentions AI context.
            text = re.sub(r"^(?:ai[- ]generated\s+)?(?:saved\s+)?(?:memory|context|summary)(?:\s+summary)?\s*:\s*",
                          "", text, flags=re.I)
        terms = Counter(tokens(text))
        terms.update(tokens(source.conversation_title))
        lengths[source.source_id] = sum(terms.values())
        counts[source.source_id] = Counter({t: count for t, count in terms.items() if t in query})
        frequency.update(query.intersection(terms))
        key = (source.platform, source.source_type, source.conversation_id or
               (source.source_filename, ((source.record_path or "").split("/") + [""])[1]))
        groups[key].append(source)
    average = sum(lengths.values()) / max(1, len(eligible))
    scores = {}
    for source in eligible:
        counter = counts[source.source_id]
        length = lengths[source.source_id]
        score = 0.0
        for term in query.intersection(counter):
            tf, df = counter[term], frequency[term]
            idf = math.log(1 + (len(eligible) - df + .5) / (df + .5))
            score += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * length / max(1, average)))
        scores[source.source_id] = score

    # Retrieve conversational context too: terse updates may omit the topic noun.
    queues = []
    for key, members in groups.items():
        matched = [s for s in members if scores[s.source_id] > 0]
        if not matched and not expansion.get("broad"):
            continue
        ranked = sorted(members, key=lambda s: (scores[s.source_id], time_key(s)), reverse=True)
        user_members = [s for s in members if s.role != "assistant"] or members
        anchors = [max(user_members, key=time_key), ranked[0], min(user_members, key=time_key)]
        ordered, seen = [], set()
        for source in anchors + ranked:
            if source.source_id not in seen:
                ordered.append(source)
                seen.add(source.source_id)
        queues.append((max(scores[s.source_id] for s in members), deque(ordered)))
    queues.sort(key=lambda pair: pair[0], reverse=True)
    candidates = sum(len(queue) for _, queue in queues)
    selected, used = [], 0
    # Round robin protects different conversations and older/latest updates.
    while any(queue for _, queue in queues):
        for _, queue in queues:
            if not queue:
                continue
            source = queue.popleft()
            size = encoded_size(source_data(source)) + 2
            if used + size <= budget:
                selected.append(source)
                used += size
    selected.sort(key=lambda s: (s.platform, str(s.conversation_id), time_key(s)))
    return Retrieval(selected, {
        "corpus_excerpts": len(eligible), "searched_excerpts": len(eligible),
        "matching_context_excerpts": candidates, "selected_excerpts": len(selected),
        "omitted_by_context_budget": candidates - len(selected), "context_bytes": used,
        "context_budget_bytes": budget, "expanded_queries": expansion["queries"],
        "broad_query": expansion.get("broad", False),
        "method": "whole-corpus BM25 with bilingual query expansion and conversation/date diversity"})


def batches(items, serializer, budget=6500, max_items=None):
    batch, used = [], 0
    for item in items:
        cost = encoded_size(serializer(item)) + 2
        if cost > budget:
            raise ValueError("One evidence item exceeds the per-call context budget.")
        if batch and (used + cost > budget or (max_items and len(batch) >= max_items)):
            yield batch
            batch, used = [], 0
        batch.append(item)
        used += cost
    if batch:
        yield batch
