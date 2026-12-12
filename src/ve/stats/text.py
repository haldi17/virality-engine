"""Lexical text similarity (TF-IDF cosine). The dedupe fallback until an embedding model is
chosen (owner decision D4); also used to find a video's failed twins by title."""

from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

_WORD = re.compile(r"[\w']+", re.UNICODE)
STOP = {"a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "for", "with", "at", "by", "from", "as", "is", "are", "was", "were", "be", "been", "this", "that", "these", "those", "it", "its", "how", "why", "what", "who", "when", "where", "which", "i", "you", "he", "she", "we", "they", "my", "your", "our", "their", "his", "her", "vs", "v", "into", "about", "over", "after", "before", "just", "than", "then", "so", "not", "no", "do", "does", "did"}


def tokens(text: str) -> list[str]:
    return [w for w in (m.group(0).lower() for m in _WORD.finditer(text or "")) if w not in STOP and len(w) > 1]


def tfidf_matrix(texts: list[str]) -> np.ndarray:
    docs = [Counter(tokens(t)) for t in texts]
    vocab = sorted({w for d in docs for w in d})
    if not vocab:
        return np.zeros((len(texts), 1))
    index = {w: i for i, w in enumerate(vocab)}
    df = Counter(w for d in docs for w in d)
    n = len(docs)
    m = np.zeros((n, len(vocab)))
    for i, d in enumerate(docs):
        for w, c in d.items():
            m[i, index[w]] = (1 + math.log(c)) * (math.log((1 + n) / (1 + df[w])) + 1)
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return m / norms


def cosine_matrix(texts: list[str]) -> np.ndarray:
    m = tfidf_matrix(texts)
    return m @ m.T
