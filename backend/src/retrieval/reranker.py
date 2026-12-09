"""Cross-Encoder Reranker cho tầng Retrieval pháp luật Việt Nam."""

import math
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from src.common.setting_config import get_settings
from src.utils.logger import setup_logger

logger = setup_logger("reranker", "reranker.log")


def _sigmoid(x: float) -> float:
    """Chuyển logit thô sang xác suất trong khoảng (0, 1) ổn định số học."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    exp_x = math.exp(x)
    return exp_x / (1.0 + exp_x)


def _format_candidate_passage(node: Dict[str, Any]) -> str:
    """Ghép tiêu đề và nội dung điều luật để Cross-Encoder chấm điểm."""
    title = str(node.get("title") or "").strip()
    body = str(node.get("full_text") or node.get("text") or "").strip()
    if title and body and title.lower() not in body[: len(title) + 20].lower():
        return f"{title}\n{body}"
    return body or title


def _truncate_at_word_boundary(text: str, limit: int) -> str:
    """Giới hạn độ dài văn bản mà không cắt giữa từ nếu có ranh giới phù hợp."""
    if limit <= 0 or len(text) <= limit:
        return text
    truncated = text[:limit]
    boundary = truncated.rfind(" ")
    return truncated[:boundary] if boundary > 0 else truncated


class CrossEncoderReranker:
    """Bộ xếp hạng lại ứng viên điều luật bằng Cross-Encoder (mặc định AITeamVN/Vietnamese_Reranker)."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
        query_char_limit: Optional[int] = None,
        passage_char_limit: Optional[int] = None,
        tokenizer: Any = None,
        model: Any = None,
    ):
        """Khởi tạo CrossEncoderReranker theo cấu hình từ Settings.

        Args:
            model_name: Tên model Hugging Face (mặc định đọc từ `settings.reranker_model_name`).
            device: Thiết bị suy luận ('cuda'/'cpu'; mặc định tự chọn nếu settings không chỉ định).
            batch_size: Kích thước batch khi chấm điểm cặp (query, passage).
            max_length: Độ dài token tối đa đầu vào Cross-Encoder.
            query_char_limit: Giới hạn ký tự chung cho query trước khi tokenize.
            passage_char_limit: Giới hạn ký tự chung cho passage trước khi tokenize.
            tokenizer: Tokenizer inject phục vụ unit test.
            model: Model inject phục vụ unit test.
        """
        settings = get_settings()
        self.model_name = model_name or settings.reranker_model_name
        resolved_device = device or settings.reranker_device
        if resolved_device is None:
            resolved_device = "cuda" if torch.cuda.is_available() else "cpu"
        elif str(resolved_device).startswith("cuda") and not torch.cuda.is_available():
            logger.warning(
                "Yêu cầu thiết bị '%s' nhưng CUDA không khả dụng, tự động chuyển về 'cpu'.",
                resolved_device,
            )
            resolved_device = "cpu"
        self.device = resolved_device
        self.batch_size = batch_size or settings.reranker_batch_size
        self.max_length = max_length or settings.reranker_max_length
        self.query_char_limit = max(
            0,
            int(
                settings.reranker_query_char_limit
                if query_char_limit is None
                else query_char_limit
            ),
        )
        self.passage_char_limit = max(
            0,
            int(
                settings.reranker_passage_char_limit
                if passage_char_limit is None
                else passage_char_limit
            ),
        )
        self.configured_max_length = self.max_length
        self.dtype_label = "float32"
        self.model_max_position_embeddings: Optional[int] = None
        self.model_revision: Optional[str] = None
        self.tokenizer = tokenizer
        self.model = model

    def load_model(self) -> None:
        """Nạp tokenizer và AutoModelForSequenceClassification vào bộ nhớ."""
        if self.model is not None and self.tokenizer is not None:
            return

        use_cuda = str(self.device).startswith("cuda") and torch.cuda.is_available()
        model_kwargs: Dict[str, Any] = {}
        if use_cuda:
            major_cc = (
                torch.cuda.get_device_capability()[0]
                if hasattr(torch.cuda, "get_device_capability")
                else 0
            )
            dtype = (
                torch.bfloat16
                if major_cc >= 8
                and hasattr(torch.cuda, "is_bf16_supported")
                and torch.cuda.is_bf16_supported()
                else torch.float16
            )
            model_kwargs["torch_dtype"] = dtype
            dtype_label = str(dtype).replace("torch.", "")
        else:
            dtype_label = "float32"
        self.dtype_label = dtype_label

        logger.info(
            "Đang nạp Cross-Encoder Reranker '%s' trên thiết bị '%s' (%s, batch_size=%d)...",
            self.model_name,
            self.device,
            dtype_label,
            self.batch_size,
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.model_name, **model_kwargs
        )
        self.model.to(self.device)
        self.model.eval()
        model_config = getattr(self.model, "config", None)
        self.model_revision = getattr(model_config, "_commit_hash", None)
        tokenizer_kwargs = (
            {"revision": self.model_revision} if self.model_revision else {}
        )
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_name, **tokenizer_kwargs
        )
        pos_limit = getattr(model_config, "max_position_embeddings", None)
        self.model_max_position_embeddings = (
            pos_limit if isinstance(pos_limit, int) else None
        )
        model_type = getattr(model_config, "model_type", "")
        if isinstance(pos_limit, int) and pos_limit > 0:
            effective_limit = (
                pos_limit - 2
                if model_type in ("roberta", "xlm-roberta", "camembert")
                and pos_limit > 2
                else pos_limit
            )
            if self.max_length > effective_limit:
                logger.info(
                    "Giới hạn max_length từ %d xuống %d theo cấu hình model '%s'.",
                    self.max_length,
                    effective_limit,
                    self.model_name,
                )
                self.max_length = effective_limit
        logger.info("Nạp Reranker '%s' hoàn tất.", self.model_name)

    def warmup(
        self,
        sample_pairs: Optional[Sequence[Tuple[str, str]]] = None,
        steps: int = 2,
    ) -> None:
        """Chạy warm-up trên thiết bị đích để ổn định CUDA allocator trước khi đo latency."""
        self.load_model()
        pairs = list(
            sample_pairs
            or [
                ("Quy định về hợp đồng vay tài sản?", "Điều 463. Hợp đồng vay tài sản.")
            ]
            * min(self.batch_size, 8)
        )
        for _ in range(max(steps, 1)):
            self.score_pairs(pairs)
        if str(self.device).startswith("cuda") and torch.cuda.is_available():
            torch.cuda.synchronize()

    def get_runtime_metadata(self) -> Dict[str, Any]:
        """Trả về thông tin cấu hình thực tế của model reranker sau khi nạp."""
        self.load_model()
        use_cuda = str(self.device).startswith("cuda") and torch.cuda.is_available()
        return {
            "model_name": self.model_name,
            "model_revision": self.model_revision,
            "device": str(self.device),
            "gpu_name": torch.cuda.get_device_name(0) if use_cuda else None,
            "dtype": self.dtype_label,
            "batch_size": self.batch_size,
            "configured_max_length": self.configured_max_length,
            "effective_max_length": self.max_length,
            "model_max_position_embeddings": self.model_max_position_embeddings,
            "query_char_limit": self.query_char_limit,
            "passage_char_limit": self.passage_char_limit,
            "input_normalization": "NFC",
            "character_truncation": "last whitespace boundary",
            "passage_format": "title + '\\n' + full_text (if title not already in prefix)",
        }

    def _prepare_pair(
        self, query: str, passage: str
    ) -> Tuple[Tuple[str, str], bool, bool]:
        """Cắt query và passage theo cùng giới hạn ký tự trước mọi tokenizer."""
        query = unicodedata.normalize("NFC", query)
        passage = unicodedata.normalize("NFC", passage)
        query_text = _truncate_at_word_boundary(query, self.query_char_limit)
        passage_text = _truncate_at_word_boundary(passage, self.passage_char_limit)
        return (
            (query_text, passage_text),
            query_text != query,
            passage_text != passage,
        )

    def measure_truncation_stats(
        self, query_candidates: Sequence[Tuple[str, Sequence[Dict[str, Any]]]]
    ) -> Dict[str, Any]:
        """Đo chính xác số cặp (query, passage) vượt quá effective_max_length (ngoài vòng đo latency)."""
        self.load_model()
        token_lengths: List[int] = []
        queries_with_truncation = 0
        input_char_truncated_pairs = 0
        query_char_truncated_pairs = 0
        passage_char_truncated_pairs = 0
        for query_text, cands in query_candidates:
            if not cands:
                continue
            prepared = [
                self._prepare_pair(query_text, _format_candidate_passage(c))
                for c in cands
            ]
            pairs = [pair for pair, _, _ in prepared]
            input_char_truncated_pairs += sum(
                query_cut or passage_cut for _, query_cut, passage_cut in prepared
            )
            query_char_truncated_pairs += sum(query_cut for _, query_cut, _ in prepared)
            passage_char_truncated_pairs += sum(
                passage_cut for _, _, passage_cut in prepared
            )
            enc = self.tokenizer(
                pairs,
                padding=False,
                truncation=False,
                return_attention_mask=False,
            )
            ids_list = (
                enc["input_ids"]
                if isinstance(enc, dict) or hasattr(enc, "__getitem__")
                else []
            )
            q_lens = [len(seq) for seq in ids_list]
            token_lengths.extend(q_lens)
            if any(length > self.max_length for length in q_lens):
                queries_with_truncation += 1

        total_pairs = len(token_lengths)
        if total_pairs == 0:
            return {
                "total_pairs": 0,
                "truncated_pairs": 0,
                "truncated_pairs_pct": 0.0,
                "queries_with_truncation": 0,
                "input_char_truncated_pairs": input_char_truncated_pairs,
                "query_char_truncated_pairs": query_char_truncated_pairs,
                "passage_char_truncated_pairs": passage_char_truncated_pairs,
                "effective_max_length": self.max_length,
                "median_tokens": 0,
                "p95_tokens": 0,
                "max_tokens": 0,
            }
        sorted_lens = sorted(token_lengths)
        truncated_pairs = sum(1 for x in sorted_lens if x > self.max_length)
        mid = sorted_lens[total_pairs // 2]
        p95_idx = min(int(round(0.95 * (total_pairs - 1))), total_pairs - 1)
        return {
            "total_pairs": total_pairs,
            "truncated_pairs": truncated_pairs,
            "truncated_pairs_pct": round(truncated_pairs / total_pairs * 100.0, 2),
            "queries_with_truncation": queries_with_truncation,
            "input_char_truncated_pairs": input_char_truncated_pairs,
            "query_char_truncated_pairs": query_char_truncated_pairs,
            "passage_char_truncated_pairs": passage_char_truncated_pairs,
            "effective_max_length": self.max_length,
            "configured_max_length": self.configured_max_length,
            "median_tokens": int(mid),
            "p95_tokens": int(sorted_lens[p95_idx]),
            "max_tokens": int(sorted_lens[-1]),
        }

    def score_pairs(self, pairs: Sequence[Tuple[str, str]]) -> List[float]:
        """Tính điểm relevance logit cho từng cặp (query, passage)."""
        if not pairs:
            return []
        self.load_model()

        # Sắp xếp theo tổng độ dài (query + passage) để gom các đoạn ngắn/dài vào cùng batch,
        # giảm padding thừa và VRAM, sau đó khôi phục đúng thứ tự ban đầu.
        prepared_pairs = [
            self._prepare_pair(query, passage)[0] for query, passage in pairs
        ]
        indexed_pairs = sorted(
            enumerate(prepared_pairs),
            key=lambda item: len(item[1][0]) + len(item[1][1]),
        )
        scores = [0.0] * len(pairs)
        with torch.inference_mode():
            for i in range(0, len(indexed_pairs), self.batch_size):
                chunk = indexed_pairs[i : i + self.batch_size]
                batch = [pair for _, pair in chunk]
                inputs = self.tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=self.max_length,
                    return_tensors="pt",
                )
                if hasattr(inputs, "to"):
                    inputs = inputs.to(self.device)
                elif isinstance(inputs, dict):
                    inputs = {
                        k: v.to(self.device) if hasattr(v, "to") else v
                        for k, v in inputs.items()
                    }
                outputs = self.model(**inputs, return_dict=True)
                logits = outputs.logits.view(-1).float().cpu().tolist()
                for (orig_idx, _), val in zip(chunk, logits):
                    scores[orig_idx] = float(val)
        return scores

    def rerank(
        self,
        query: str,
        candidates: Sequence[Dict[str, Any]],
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Chấm điểm lại và sắp xếp danh sách ứng viên theo mức độ liên quan với query."""
        if not query or not query.strip() or not candidates:
            return list(candidates[:top_k]) if top_k else list(candidates)

        pairs = [(query, _format_candidate_passage(c)) for c in candidates]
        raw_logits = self.score_pairs(pairs)

        reranked: List[Dict[str, Any]] = []
        for node, logit in zip(candidates, raw_logits):
            prob = _sigmoid(logit)
            item = dict(node)
            item["pre_rerank_rank"] = node.get("rank")
            item["pre_rerank_score"] = node.get("score")
            item["rerank_logit"] = round(float(logit), 6)
            item["rerank_score"] = round(float(prob), 6)
            item["score"] = round(float(prob), 6)
            src = str(node.get("retrieval_source") or "hybrid")
            item["retrieval_source"] = (
                src if src.endswith("+rerank") else f"{src}+rerank"
            )
            reranked.append(item)

        reranked.sort(key=lambda x: x["rerank_logit"], reverse=True)
        limit = top_k if top_k is not None else len(reranked)
        final_list = reranked[:limit]
        for final_rank, item in enumerate(final_list, 1):
            item["rank"] = final_rank
        return final_list
