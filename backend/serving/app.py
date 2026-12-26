import json
import os
import time

import gradio as gr
import spaces
import torch
from peft import PeftModel
from sentence_transformers import CrossEncoder
from transformers import AutoModelForCausalLM, AutoTokenizer


@spaces.GPU
def _dummy_gpu():
    return None


# =========================================================
# 1. RERANKER MODEL (BAAI/bge-reranker-v2-m3)
# =========================================================
MODEL_NAME = "BAAI/bge-reranker-v2-m3"

model = CrossEncoder(
    MODEL_NAME,
    max_length=1024,
    device="cpu",
)

model.model.float()
model.model.eval()


def rerank_documents(query: str, texts: str):
    if not query.strip() or not texts.strip():
        return {"error": "Query or documents are empty"}

    start = time.perf_counter()
    documents = json.loads(texts)
    pairs = [[query, str(doc)] for doc in documents]

    with torch.no_grad():
        logits = model.predict(
            pairs,
            activation_fn=torch.nn.Identity(),
            show_progress_bar=False,
        )
        logits = torch.tensor(logits, dtype=torch.float32)
        scores = torch.sigmoid(logits).tolist()

    results = [
        {
            "text": doc,
            "raw_logit": round(float(logit), 6),
            "score": round(float(score), 6),
        }
        for doc, logit, score in zip(documents, logits.tolist(), scores)
    ]
    results.sort(key=lambda x: x["score"], reverse=True)

    end = time.perf_counter()
    elapsed_time = end - start
    print(f"Latency: {elapsed_time:.4f} seconds\n")

    return {
        "results": results,
        "latency": elapsed_time,
        "debug": {
            "number_of_documents": len(documents),
            "logits": logits.tolist(),
            "min_score": min(scores),
            "max_score": max(scores),
        },
    }


# =========================================================
# 2. LEGAL LLM MODEL (Qwen3-4B + PEFT Adapter) - CPU SAFE
# =========================================================
BASE_MODEL_ID = os.getenv("BASE_MODEL_ID", "Qwen/Qwen3-4B-Instruct-2507")
ADAPTER_MODEL_ID = os.getenv(
    "ADAPTER_MODEL_ID", "tmtdev/Qwen3-4B-Instruct-2507-Legal-Multitask-V5"
)
HF_TOKEN = os.getenv("HF_TOKEN", None)

device = torch.device("cpu")

legal_tokenizer = AutoTokenizer.from_pretrained(
    BASE_MODEL_ID, token=HF_TOKEN, trust_remote_code=True
)
if legal_tokenizer.pad_token is None:
    legal_tokenizer.pad_token = legal_tokenizer.eos_token

legal_base_model = AutoModelForCausalLM.from_pretrained(
    BASE_MODEL_ID,
    token=HF_TOKEN,
    torch_dtype=torch.float32,
    device_map={"": "cpu"},
    low_cpu_mem_usage=True,
    trust_remote_code=True,
)

legal_model = PeftModel.from_pretrained(
    model=legal_base_model,
    model_id=ADAPTER_MODEL_ID,
    token=HF_TOKEN,
    torch_device="cpu",
)


legal_model.eval()


def get_stop_ids(tokenizer) -> list[int]:
    im_end_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    stop_ids = [tokenizer.eos_token_id]
    if (
        im_end_id is not None
        and im_end_id != tokenizer.unk_token_id
        and im_end_id not in stop_ids
    ):
        stop_ids.append(im_end_id)
    return stop_ids


def generate_answer(task_id, messages, extras) -> dict:
    params = extras.get("params", {})
    output_format = extras.get("output_format", "text")
    task_id = task_id.upper()

    result = {"task": task_id, "output": None, "latency": None}
    error = None
    start = time.perf_counter()

    try:
        if task_id == "LEGAL_FACT_EXTRACTION":
            print("Running LEGAL_FACT_EXTRACTION task...")
            result = {
                "task": "LEGAL_FACT_EXTRACTION",
                "output": "This is a sample output for the LEGAL_FACT_EXTRACTION task.",
            }
        else:
            print(f"Running {task_id} task...")
            inputs = legal_tokenizer.apply_chat_template(
                messages,
                tokenizer=True,
                add_generation_prompt=True,
                return_tensors="pt",
                return_dict=True,
            ).to(legal_model.device)

            input_len = inputs["input_ids"].shape[1]

            temperature = params.get("temperature", 0.2)
            do_sample = temperature > 0

            generate_kwargs = {
                **inputs,
                "max_new_tokens": params.get("max_new_tokens", 1024),
                "do_sample": do_sample,
                "eos_token_id": get_stop_ids(legal_tokenizer),
                "pad_token_id": legal_tokenizer.pad_token_id,
                "use_cache": True,
                "repetition_penalty": params.get("repetition_penalty", 1.0),
            }
            if do_sample:
                generate_kwargs.update(
                    temperature=temperature,
                    top_p=params.get("top_p", 0.9),
                    top_k=params.get("top_k", 20),
                    min_p=params.get("min_p", 0.05),
                )

            with torch.inference_mode():
                outputs = legal_model.generate(**generate_kwargs)

            raw = legal_tokenizer.decode(
                outputs[0][input_len:],
                skip_special_tokens=True,
            ).strip()

            result = {"task": task_id, "output": raw}
    except Exception as e:
        print(f"Error occurred while processing task {task_id}: {e}")
        result = {"task": task_id, "output": None}
        error = str(e)
    finally:
        end = time.perf_counter()
        elapsed_time = end - start
        print(f"Task {task_id} completed in {elapsed_time:.4f} seconds.")
        result["latency"] = elapsed_time

    return {
        "success": error is None,
        "result": result,
        "message": error if error else "Task completed successfully.",
        "error": error,
    }


def _generate_answer_api(payload: str) -> dict:
    payload = json.loads(payload) if isinstance(payload, str) else payload

    payload = payload or {}
    task_id = (
        payload.get("task_id") or payload.get("tsk_id") or "LEGAL_QUESTION_ANSWERING"
    )
    messages = payload.get("messages", [])
    extras = payload.get("extras", {})
    return generate_answer(task_id=task_id, messages=messages, extras=extras)


# =========================================================
# 3. GRADIO SERVER - TABS & 2 INDEPENDENT APIs
# =========================================================
with gr.Blocks(title="Legal AI - Reranker & Qwen3") as demo:
    gr.Markdown("# Legal AI - Reranker & Qwen3")
    gr.Markdown(
        f"Reranker: `{MODEL_NAME}` (`cpu`) | Legal LLM: `{ADAPTER_MODEL_ID}` (`{device}`)"
    )

    with gr.Tab("Rerank"):
        query = gr.Textbox(
            label="Input",
            value="Đông Nam muốn thiết lập một văn bản thỏa thuận mua bán ô tô cũ với Mai Thị Ngọc.",
        )
        texts = gr.Textbox(
            label="Texts JSON",
            lines=5,
            value=json.dumps(
                [
                    "Điều kiện có hiệu lực của giao dịch dân sự: Chủ thể có năng lực hành vi dân sự, hoàn toàn tự nguyện.",
                    "Hướng dẫn cách làm bánh mì Việt Nam giòn ngon tại nhà.",
                ],
                ensure_ascii=False,
                indent=2,
            ),
        )
        rerank_output = gr.JSON(label="Reranking Results")
        rerank_button = gr.Button("Rerank")
        rerank_button.click(
            fn=rerank_documents,
            inputs=[query, texts],
            outputs=rerank_output,
            api_name="rerank",
        )

    with gr.Tab("Legal Generation"):
        payload = gr.Textbox(
            label="Payload JSON",
            lines=20,
            value=json.dumps(
                {
                    "task_id": "LEGAL_QUESTION_ANSWERING",
                    "messages": [
                        {
                            "role": "system",
                            "content": "Bạn là chuyên gia / luật sự pháp lý Việt Nam có nhiều kinh nghiệm hỏi đáp pháp luật. Trả lời ngắn gọn súc tích.",
                        },
                        {
                            "role": "user",
                            "content": "Giải thích điều kiện có hiệu lực của giao dịch dân sự.",
                        },
                    ],
                    "extras": {
                        "params": {
                            "max_new_tokens": 512,
                            "temperature": 0.2,
                            "top_p": 0.9,
                            "repetition_penalty": 1.0,
                            "top_k": 20,
                        },
                        "output_format": "text",
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        gen_output = gr.JSON(label="Response")
        generation_button = gr.Button("Generate")
        generation_button.click(
            fn=_generate_answer_api,
            inputs=payload,
            outputs=gen_output,
            api_name="generate",
        )


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1).launch(
        server_name="0.0.0.0",
        server_port=int(os.getenv("PORT", "7860")),
        ssr_mode=False,
    )
