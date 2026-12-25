"""CLI chạy LLM judge đánh giá prediction QA.


cd backend
python scripts\run_llm_judge_eval.py --limit 2

# Chạy full file variant_reasoning
python scripts\run_llm_judge_eval.py `
  --input-file experiments/eval/reasoning/without_and_with_verification.jsonl `
  --eval-output-file experiments/eval/reasoning/llm_judge_eval_result.json
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.eval.qa_evaluator import EvalQa


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Đánh giá prediction QA bằng LLM judge"
    )
    parser.add_argument(
        "--input-file",
        type=str,
        default="experiments/eval/reasoning/without_and_with_verification.jsonl",
        help="File JSONL chứa prediction cần đánh giá",
    )
    parser.add_argument(
        "--eval-output-file",
        type=str,
        default="experiments/eval/reasoning/llm_judge_eval_result_verification.json",
        help="File JSON kết quả eval",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số row cần đánh giá",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy eval và in tóm tắt.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    try:
        evaluator = EvalQa(
            predict_file=Path(args.input_file),
            eval_output_file=Path(args.eval_output_file),
        )
        result = evaluator.evaluate(limit=args.limit)
    except CustomException as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        return 1
    report = result.get("report", {})
    print(
        json.dumps(
            {
                "items": len(result.get("items", [])),
                "report": {
                    "pass_rate": report.get("pass_rate"),
                    "faithfulness_mean": report.get("faithfulness_mean"),
                    "answer_relevance_mean": report.get("answer_relevance_mean"),
                    "skipped_count": report.get("skipped_count"),
                    "error_count": report.get("error_count"),
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
