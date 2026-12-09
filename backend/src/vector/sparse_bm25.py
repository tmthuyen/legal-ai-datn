"""Mã hóa Sparse Vector BM25 cho văn bản pháp luật tiếng Việt tương thích Qdrant Modifier.IDF."""

import re
import unicodedata
import zlib
from collections import Counter, defaultdict
from typing import Dict, List, Sequence, Tuple

_VIETNAMESE_TOKEN_PATTERN = re.compile(
    r"[a-z0-9àáâãèéêìíòóôõùúýăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]+"
)


def tokenize_vietnamese_legal(
    text: str, ngram_range: Tuple[int, int] = (1, 2)
) -> List[str]:
    """Tách từ/âm tiết và tạo n-gram cho văn bản pháp luật tiếng Việt.

    Hỗ trợ chuẩn hóa Unicode NFC, chuyển chữ thường và sinh unigram + bigram
    để bắt các thuật ngữ pháp lý ghép (ví dụ: 'bồi_thường', 'thiệt_hại', 'đặt_cọc').
    """
    if not text or not isinstance(text, str):
        return []

    text = unicodedata.normalize("NFC", text.lower())
    syllables = _VIETNAMESE_TOKEN_PATTERN.findall(text)
    if not syllables:
        return []

    tokens: List[str] = list(syllables)
    if ngram_range[1] >= 2 and len(syllables) >= 2:
        tokens.extend(
            f"{syllables[i]}_{syllables[i + 1]}" for i in range(len(syllables) - 1)
        )
    return tokens


def token_to_sparse_id(token: str) -> int:
    """Băm token sang ID số nguyên dương 31-bit tất định cho Qdrant SparseVector."""
    return zlib.crc32(token.encode("utf-8")) & 0x7FFFFFFF


def encode_bm25_documents(
    documents: Sequence[str], k1: float = 1.5, b: float = 0.75
) -> List[Tuple[List[int], List[float]]]:
    """Tính SparseVector (indices, tf_saturated) cho danh sách tài liệu.

    Áp dụng công thức bão hòa BM25 TF để kết hợp với Modifier.IDF phía Qdrant:
        value = freq * (k1 + 1) / (freq + k1 * (1 - b + b * doc_len / avgdl))
    """
    if not documents:
        return []

    tokenized_docs = [tokenize_vietnamese_legal(doc) for doc in documents]
    doc_lens = [len(tokens) for tokens in tokenized_docs]
    non_empty_lens = [length for length in doc_lens if length > 0]
    avgdl = sum(non_empty_lens) / len(non_empty_lens) if non_empty_lens else 1.0

    encoded: List[Tuple[List[int], List[float]]] = []
    for tokens, doc_len in zip(tokenized_docs, doc_lens):
        if not tokens:
            encoded.append(([], []))
            continue

        id_freqs: Dict[int, int] = defaultdict(int)
        for token in tokens:
            id_freqs[token_to_sparse_id(token)] += 1

        norm = k1 * (1.0 - b + b * (doc_len / avgdl))
        indices = sorted(id_freqs.keys())
        values = [
            float((id_freqs[idx] * (k1 + 1.0)) / (id_freqs[idx] + norm))
            for idx in indices
        ]
        encoded.append((indices, values))

    return encoded


def encode_bm25_query(query: str) -> Tuple[List[int], List[float]]:
    """Mã hóa câu truy vấn thành SparseVector (indices, term_freqs) cho Qdrant."""
    tokens = tokenize_vietnamese_legal(query)
    if not tokens:
        return [], []

    id_freqs = Counter(token_to_sparse_id(token) for token in tokens)
    indices = sorted(id_freqs.keys())
    values = [float(id_freqs[idx]) for idx in indices]
    return indices, values
