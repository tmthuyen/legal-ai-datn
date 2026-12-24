from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Cấu hình ứng dụng đọc từ biến môi trường và file .env."""

    app_name: str = "legal-ai"
    app_version: str = "0.1.0"
    app_port: int = 8090
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: str = "password_not_set"
    neo4j_database: str = "legalai"

    # Embedding model configurations
    embedding_model_name: str = "darklethelong/vnlegal-lal"
    embedding_device: str = "cpu"
    embedding_batch_size: int = 4
    chroma_path: Path = BACKEND_ROOT / "data" / "chroma"
    chroma_collection: str = "legal_articles"
    qdrant_path: Path = BACKEND_ROOT / "data" / "qdrant"
    qdrant_url: Optional[str] = None
    qdrant_collection: str = "legal_articles"
    vector_backend: Literal["neo4j", "chroma", "qdrant"] = "qdrant"
    vector_index_name: str = "article_embeddings_idx"

    # Hybrid Search (Weighted RRF Stage 1) configurations
    hybrid_rrf_k: int = 60
    hybrid_weight_semantic: float = 0.7
    hybrid_weight_bm25: float = 0.3

    # =========================================================
    # Reranker (Cross-Encoder) configurations
    reranker_enabled: bool = True
    reranker_backend: Literal["local", "gradio_api"] = "local"
    reranker_api_space: str = "tmtdev/bge-reranker-v2-m3-api"
    reranker_api_name: str = "/rerank"
    reranker_model_name: str = "BAAI/bge-reranker-v2-m3"
    reranker_device: Optional[str] = None
    reranker_batch_size: int = 8
    reranker_max_length: int = 2304
    reranker_query_char_limit: int = 0
    reranker_passage_char_limit: int = 0
    reranker_candidate_multiplier: int = 3
    reranker_min_candidates: int = 30
    reranker_fusion_mode: Literal["none", "minmax", "rank_fusion"] = "minmax"
    reranker_fusion_alpha: float = 0.4
    # =========================================================

    # =========================================================
    # Reasoning model configurations: OLDDDDDDDDD
    hf_base_model: str = "ntphuc149/ViLegalQwen2.5-1.5B-Base"
    hf_model_id: str = "tmtdev/ViLegalQwen2.5-CitationInference-V1"
    hf_revision: str = Field(
        default="main",
        validation_alias=AliasChoices("HF_REVISION", "REVISION"),
    )
    # =========================================================

    # =========================================================
    # legal model
    legal_model_name: str = "Qwen3-4b-Instruct-2507-Legal-V3"
    legal_base_url: str = "http://localhost:8085/v1"
    legal_api_key: Optional[str] = None
    legal_gradio_endpoint_url: str = "http://localhost:8085/api/v1/generate"
    legal_llm_type: Literal[
        "legal_gpt", "legal_gemini", "legal_llama", "legal_gradio"
    ] = "legal_gradio"
    # =========================================================

    # =========================================================
    # LLM generation configurations (offline dataset generation only)
    llm_provider: Literal["gemini", "openai"] = "gemini"
    llm_model: str = "gemini-2.5-flash"
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_base_url: Optional[str] = None
    llm_temperature: float = 0.4
    llm_max_output_tokens: int = 16384
    llm_timeout_seconds: int = 120
    llm_max_retries: int = 5
    llm_min_request_interval_seconds: float = 4.2
    llm_retry_max_wait_seconds: float = 90.0
    llm_enable_judge: bool = True
    # =========================================================

    # =========================================================
    # PostgreSQL (dùng chung với Go services)
    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str = "legalai"
    db_password: str = "legalai"
    db_name: str = "legalai"
    db_sslmode: str = "disable"

    # JWT (xác thực access token do Go phát hành)
    jwt_secret: str = ""
    # =========================================================

    # RAG run store
    rag_run_store_dir: Path = BACKEND_ROOT / "src" / "rag" / "rag_runs"

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.development", ".env.production"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def allowed_origins(self) -> list[str]:
        """Trả về danh sách origin CORS đã được chuẩn hóa."""
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]

    @property
    def database_url(self) -> str:
        """Tạo DSN PostgreSQL cho SQLAlchemy psycopg."""
        return (
            f"postgresql+psycopg://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


@lru_cache
def get_settings() -> Settings:
    """Lấy singleton Settings cho toàn ứng dụng."""
    return Settings()
