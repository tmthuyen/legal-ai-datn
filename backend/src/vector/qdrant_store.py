"""Persistent cosine + sparse BM25 vector store dùng Qdrant (local path và server URL)."""

import json
import math
import pathlib
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple, Union

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    Fusion,
    FusionQuery,
    MatchValue,
    Modifier,
    PointStruct,
    Prefetch,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)

from src.utils.logger import setup_logger
from src.vector.sparse_bm25 import encode_bm25_documents, encode_bm25_query

logger = setup_logger("qdrant_store", "qdrant_store.log")

NAMESPACE_QDRANT = uuid.NAMESPACE_DNS


class _QdrantCollectionProxy:
    """Proxy tương thích với interface collection của Chroma."""

    def __init__(self, store: "QdrantVectorStore"):
        self._store = store

    @property
    def metadata(self) -> Dict[str, Any]:
        return self._store.metadata

    def modify(self, metadata: Optional[Dict[str, Any]] = None) -> None:
        if metadata:
            self._store.update_metadata(metadata)

    def count(self) -> int:
        return self._store.count()

    def get(
        self,
        ids: Optional[List[str]] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        include: Optional[List[str]] = None,
    ) -> Dict[str, List[Any]]:
        include_vectors = include is None or "embeddings" in include
        data = self._store.get(ids=ids, include_vectors=include_vectors)
        if ids is None and limit is not None:
            end = offset + limit
            return {k: v[offset:end] for k, v in data.items()}
        return data


class QdrantVectorStore:
    """Lưu Article vectors trên Qdrant (Dense Cosine + Sparse BM25 IDF) với UUID5 từ node_id."""

    def __init__(
        self,
        location: Any,
        collection_name: str,
        model_name: str,
        dimension: int,
        create: bool = True,
        meta_path: Optional[Union[str, pathlib.Path]] = None,
    ):
        """Khởi tạo QdrantVectorStore.

        Args:
            location: Đường dẫn Path/str tới thư mục lưu local hoặc URL server (vd: http://localhost:6333).
            collection_name: Tên collection.
            model_name: Tên model embedding để kiểm tra tính nhất quán.
            dimension: Số chiều dense vector (vd: 1024).
            create: Có tạo collection mới nếu chưa tồn tại hay không.
            meta_path: Đường dẫn file metadata tùy chọn (hữu ích khi dùng server URL).
        """
        loc_str = str(location)
        if loc_str.startswith("http://") or loc_str.startswith("https://"):
            if sys.platform.startswith("win") and "://localhost" in loc_str:
                loc_str = loc_str.replace("://localhost", "://127.0.0.1", 1)
            self.client = QdrantClient(url=loc_str, timeout=60)
            self._meta_file = pathlib.Path(meta_path) if meta_path else None
        else:
            p = pathlib.Path(loc_str)
            p.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(p))
            self._meta_file = (
                pathlib.Path(meta_path)
                if meta_path
                else (p / f"{collection_name}_meta.json")
            )

        self.dimension = dimension
        self.name = collection_name
        self.model_name = model_name
        self.collection = _QdrantCollectionProxy(self)
        self.is_named_dense = True
        self.has_sparse_bm25 = True

        initial_meta = {"embedding_model": model_name, "dimension": dimension}

        exists = self.client.collection_exists(collection_name)
        if not exists:
            if not create:
                self.client.close()
                raise ValueError(f"Collection '{collection_name}' không tồn tại.")
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config={
                    "dense": VectorParams(size=dimension, distance=Distance.COSINE)
                },
                sparse_vectors_config={
                    "bm25": SparseVectorParams(modifier=Modifier.IDF)
                },
            )
            self._save_metadata(initial_meta)
        else:
            col_info = self.client.get_collection(collection_name)
            params = col_info.config.params.vectors
            if isinstance(params, dict):
                self.is_named_dense = "dense" in params
                dense_cfg = params.get("dense") or next(iter(params.values()), None)
                size = (
                    dense_cfg.get("size")
                    if isinstance(dense_cfg, dict)
                    else getattr(dense_cfg, "size", None)
                )
                dist = (
                    dense_cfg.get("distance")
                    if isinstance(dense_cfg, dict)
                    else getattr(dense_cfg, "distance", None)
                )
            else:
                self.is_named_dense = False
                size = getattr(params, "size", None)
                dist = getattr(params, "distance", None)

            if size != dimension:
                self.client.close()
                raise ValueError(
                    f"Collection dimension ({size}) không khớp cấu hình ({dimension})."
                )
            if dist not in (Distance.COSINE, "Cosine", "cosine"):
                self.client.close()
                raise ValueError("Collection phải dùng cosine; không tự đổi metric.")

            sparse_params = getattr(col_info.config.params, "sparse_vectors", None)
            self.has_sparse_bm25 = (
                isinstance(sparse_params, dict) and "bm25" in sparse_params
            )

            meta = self.metadata
            if meta.get("embedding_model") and meta["embedding_model"] != model_name:
                self.client.close()
                raise ValueError(
                    f"Collection dùng model '{meta['embedding_model']}', khác model hiện tại '{model_name}'."
                )

    def _meta_filepath(self) -> Optional[pathlib.Path]:
        return self._meta_file

    @property
    def metadata(self) -> Dict[str, Any]:
        """Đọc metadata của collection từ file lưu trữ."""
        if self._meta_file and self._meta_file.exists():
            try:
                with open(self._meta_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning("Không thể đọc metadata file %s: %s", self._meta_file, e)
        return {"embedding_model": self.model_name, "dimension": self.dimension}

    def _save_metadata(self, meta: Dict[str, Any]) -> None:
        if self._meta_file:
            try:
                self._meta_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self._meta_file, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.warning("Không thể ghi metadata file %s: %s", self._meta_file, e)

    def update_metadata(self, updates: Dict[str, Any]) -> None:
        """Cập nhật thêm metadata."""
        current = self.metadata
        current.update(updates)
        self._save_metadata(current)

    def _validate_vectors(self, vectors: List[Any]) -> None:
        """Từ chối vector sai chiều, không hữu hạn hoặc có norm bằng không."""
        for vector in vectors:
            if len(vector) != self.dimension or not all(
                math.isfinite(v) for v in vector
            ):
                raise ValueError("Vector sai dimension hoặc chứa NaN/Inf.")
            if not any(v != 0 for v in vector):
                raise ValueError("Cosine không xác định cho vector zero.")

    def _to_uuid(self, node_id: str) -> str:
        """Chuyển node_id dạng chuỗi sang deterministic UUID chuỗi cho Qdrant."""
        return str(uuid.uuid5(NAMESPACE_QDRANT, node_id))

    @staticmethod
    def _build_document_filter(document_filter: Optional[str]) -> Optional[Filter]:
        if not document_filter:
            return None
        return Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=document_filter),
                )
            ]
        )

    @staticmethod
    def _format_hits(
        points: List[Any], normalize_cosine: bool = False
    ) -> List[Dict[str, Any]]:
        results = []
        for hit in points:
            payload = hit.payload or {}
            node_id = payload.get("node_id", "")
            raw_score = float(hit.score)
            score = (
                max(0.0, min(1.0, (1.0 + raw_score) / 2.0))
                if normalize_cosine
                else raw_score
            )
            results.append(
                {
                    "node_id": node_id,
                    "score": score,
                    "metadata": payload,
                }
            )
        return results

    def upsert(
        self,
        ids: List[str],
        embeddings: Any,
        documents: List[str],
        metadatas: List[Dict[str, Any]],
    ) -> None:
        """Ghi idempotent các điểm vector (dense + sparse BM25) vào Qdrant."""
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Danh sách IDs rỗng hoặc trùng.")
        if not (len(ids) == len(embeddings) == len(documents) == len(metadatas)):
            raise ValueError("Số lượng record không khớp.")
        self._validate_vectors(embeddings)
        for nid, meta, text in zip(ids, metadatas, documents):
            if meta.get("node_id") != nid or meta.get("label") != "Article":
                raise ValueError("Metadata phải trỏ đúng Article node_id.")
            if not text.strip() or not meta.get("document_id"):
                raise ValueError("Thiếu enriched text/document_id.")

        sparse_pairs = (
            encode_bm25_documents(documents) if self.has_sparse_bm25 else None
        )

        points = []
        for idx, (nid, emb, doc, meta) in enumerate(
            zip(ids, embeddings, documents, metadatas)
        ):
            point_id = self._to_uuid(nid)
            payload = {
                **meta,
                "node_id": nid,
                "document": doc,
            }
            vec = emb.tolist() if hasattr(emb, "tolist") else list(emb)
            if self.is_named_dense:
                vector_data: Any = {"dense": vec}
                if sparse_pairs is not None:
                    sp_indices, sp_values = sparse_pairs[idx]
                    vector_data["bm25"] = SparseVector(
                        indices=sp_indices, values=sp_values
                    )
            else:
                vector_data = vec
            points.append(PointStruct(id=point_id, vector=vector_data, payload=payload))

        batch_size = 500
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            self.client.upsert(collection_name=self.name, points=batch)

        logger.info(
            "Upsert %d Article vectors (dense%s) vào Qdrant collection %s",
            len(ids),
            "+bm25" if self.has_sparse_bm25 else "",
            self.name,
        )

    def query(
        self,
        vector: Any,
        top_k: int = 5,
        document_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Tìm dense vector top-k; chuyển cosine score [-1, 1] sang [0, 1]."""
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k phải là số nguyên dương.")
        self._validate_vectors([vector])
        total_count = self.count()
        if not total_count:
            return []

        query_filter = self._build_document_filter(document_filter)
        vec = vector.tolist() if hasattr(vector, "tolist") else list(vector)
        res = self.client.query_points(
            collection_name=self.name,
            query=vec,
            using="dense" if self.is_named_dense else None,
            limit=min(top_k, total_count),
            query_filter=query_filter,
            with_payload=True,
        )
        return self._format_hits(res.points, normalize_cosine=True)

    def query_sparse(
        self,
        query: Union[str, Tuple[List[int], List[float]]],
        top_k: int = 10,
        document_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Tìm kiếm lexical BM25 bằng Qdrant Sparse Vector (Modifier.IDF)."""
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k phải là số nguyên dương.")
        if not self.has_sparse_bm25:
            raise ValueError(
                f"Collection '{self.name}' chưa cấu hình sparse vector 'bm25'."
            )

        total_count = self.count()
        if not total_count:
            return []

        if isinstance(query, str):
            indices, values = encode_bm25_query(query)
        else:
            indices, values = query

        if not indices:
            return []

        query_filter = self._build_document_filter(document_filter)
        res = self.client.query_points(
            collection_name=self.name,
            query=SparseVector(indices=indices, values=values),
            using="bm25",
            limit=min(top_k, total_count),
            query_filter=query_filter,
            with_payload=True,
        )
        return self._format_hits(res.points, normalize_cosine=False)

    def query_hybrid(
        self,
        dense_vector: Any,
        query_text: str,
        top_k: int = 10,
        document_filter: Optional[str] = None,
        candidate_multiplier: int = 3,
    ) -> List[Dict[str, Any]]:
        """Tìm kiếm Hybrid (Dense Cosine + Sparse BM25) dùng Native RRF của Qdrant."""
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k phải là số nguyên dương.")
        self._validate_vectors([dense_vector])
        total_count = self.count()
        if not total_count:
            return []

        sparse_indices, sparse_values = (
            encode_bm25_query(query_text) if self.has_sparse_bm25 else ([], [])
        )
        if not self.has_sparse_bm25 or not sparse_indices:
            return self.query(
                dense_vector, top_k=top_k, document_filter=document_filter
            )

        query_filter = self._build_document_filter(document_filter)
        fetch_k = min(max(top_k * candidate_multiplier, 20), total_count)
        vec = (
            dense_vector.tolist()
            if hasattr(dense_vector, "tolist")
            else list(dense_vector)
        )

        res = self.client.query_points(
            collection_name=self.name,
            prefetch=[
                Prefetch(
                    query=vec,
                    using="dense" if self.is_named_dense else None,
                    limit=fetch_k,
                    filter=query_filter,
                ),
                Prefetch(
                    query=SparseVector(indices=sparse_indices, values=sparse_values),
                    using="bm25",
                    limit=fetch_k,
                    filter=query_filter,
                ),
            ],
            query=FusionQuery(fusion=Fusion.RRF),
            limit=min(top_k, total_count),
            with_payload=True,
        )
        return self._format_hits(res.points, normalize_cosine=False)

    def count(self) -> int:
        """Đếm số lượng record trong collection."""
        try:
            return self.client.count(collection_name=self.name).count
        except Exception:
            return 0

    def close(self) -> None:
        """Đóng client giải phóng tài nguyên."""
        self.client.close()

    def get(
        self, ids: Optional[List[str]] = None, include_vectors: bool = True
    ) -> Dict[str, List[Any]]:
        """Đọc record phục vụ audit và migration."""
        if ids is not None:
            point_ids = [self._to_uuid(nid) for nid in ids]
            records = self.client.retrieve(
                collection_name=self.name,
                ids=point_ids,
                with_payload=True,
                with_vectors=include_vectors,
            )
        else:
            records, _ = self.client.scroll(
                collection_name=self.name,
                limit=10000,
                with_payload=True,
                with_vectors=include_vectors,
            )

        res_ids = []
        res_docs = []
        res_metas = []
        res_embeddings = []
        for r in records:
            p = r.payload or {}
            res_ids.append(p.get("node_id", ""))
            res_docs.append(p.get("document", ""))
            res_metas.append(p)
            vec = r.vector
            if isinstance(vec, dict):
                vec = vec.get("dense")
            res_embeddings.append(vec)

        return {
            "ids": res_ids,
            "documents": res_docs,
            "metadatas": res_metas,
            "embeddings": res_embeddings,
        }
