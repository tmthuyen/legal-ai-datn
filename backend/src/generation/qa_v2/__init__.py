"""Package sinh QA thường V2 từ selected article context."""

from src.generation.qa_v2.service import run_generation_v2
from src.generation.qa_v2.validator import validate_dataset_v2

__all__ = ["run_generation_v2", "validate_dataset_v2"]
