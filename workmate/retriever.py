"""Small retrieval layer (the "R" in RAG).

The original version embedded text with a Nomic model hosted on the company
network and searched it in Weaviate. Neither is reachable now, so the demo
uses TF-IDF vectors with cosine similarity. It needs no extra service, and
the tools that use it return the retrieved passages to the model, which
writes the answer from them.
"""
from __future__ import annotations

import re
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .db import DATA_DIR

POLICY_FILE = DATA_DIR / "hr_policy.md"

# A few synonyms so everyday words match the menu and handbook wording
SYNONYMS = {
    "protein": "protein high-protein paneer chicken egg soya whey",
    "healthy": "healthy low calorie salad bowl light",
    "light": "light low calorie",
    "spicy": "spicy chilli hot",
    "sweet": "sweet dessert",
    "dessert": "dessert sweet brownie",
    "drink": "drink beverage",
    "breakfast": "breakfast paratha idli dosa",
    "wfh": "work from home",
    "earned": "accrued earned",
    "pto": "leave",
    "vacation": "leave accrued",
}


def _expand(query: str) -> str:
    words = re.findall(r"[a-z]+", query.lower())
    return query + " " + " ".join(SYNONYMS[w] for w in words if w in SYNONYMS)


class Retriever:
    def __init__(self, docs: list[str]):
        self.docs = docs
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(docs)

    def search(self, query: str, k: int = 5) -> list[tuple[int, float]]:
        q = self.vectorizer.transform([_expand(query)])
        scores = cosine_similarity(q, self.matrix)[0]
        ranked = scores.argsort()[::-1][:k]
        return [(int(i), float(scores[i])) for i in ranked if scores[i] > 0]


def food_doc(item: dict) -> str:
    return (f"{item['food_name']}. {item['description']} Counter: {item['counter']}. {item['diet']}. "
            f"Ingredients: {item['ingredients']}. Spice: {item['spice']}. "
            f"{'high protein' if item['protein_g'] >= 25 else ''} {'low calorie light' if item['calories'] <= 350 else ''}")


@lru_cache(maxsize=1)
def policy_chunks() -> list[tuple[str, str]]:
    """Split the handbook into (heading, text) sections."""
    text = POLICY_FILE.read_text(encoding="utf-8")
    chunks = []
    for part in re.split(r"\n## ", text)[1:]:
        heading, _, body = part.partition("\n")
        chunks.append((heading.strip(), body.strip()))
    return chunks


@lru_cache(maxsize=1)
def policy_retriever() -> Retriever:
    return Retriever([f"{h}. {b}" for h, b in policy_chunks()])


_menu_cache: dict[tuple, Retriever] = {}


def menu_retriever(items: list[dict]) -> Retriever:
    key = tuple(i["food_id"] for i in items)
    if key not in _menu_cache:
        _menu_cache[key] = Retriever([food_doc(i) for i in items])
    return _menu_cache[key]
