import json
import os
import time

import gradio as gr
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


BASE_MODEL_ID = os.getenv("BASE_MODEL_ID", "Qwen/Qwen3-4B-Instruct-2507")
FACT_ADAPTER_ID = os.getenv("FACT_ADAPTER_ID", "tmtdev/Legal-Fact-V4")
QA_ADAPTER_ID = os.getenv(
    "QA_ADAPTER_ID", "tmtdev/Qwen3-4B-Instruct-2507-Legal-Multitask-V5"
)
HF_TOKEN = os.getenv("HF_TOKEN") or None
LOAD_IN_4BIT = os.getenv("LOAD_IN_4BIT", "true").lower() in {"1", "true", "yes", "on"}
PORT = int(os.getenv("PORT", "7860"))
SHARE = os.getenv("SHARE", "true").lower() in {"1", "true", "yes", "on"}

ADAPTERS = {
    "fact": FACT_ADAPTER_ID,
    "qa": QA_ADAPTER_ID,
}


def load_models():
    tokenizer = AutoTokenizer.from_pretrained(
        BASE_MODEL_ID, token=HF_TOKEN, trust_remote_code=True
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    load_kwargs = {
        "token": HF_TOKEN,
        "trust_remote_code": True,
    }

    if LOAD_IN_4BIT and torch.cuda.is_available():
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
        load_kwargs.update(
            {
                "quantization_config": bnb_config,
                "device_map": "auto",
                "torch_dtype": torch.float16,
            }
        )
    elif torch.cuda.is_available():
        load_kwargs.update(
            {
                "device_map": "auto",
                "torch_dtype": torch.float16,
            }
        )
    else:
        load_kwargs.update(
            {
                "device_map": {"": "cpu"},
                "torch_dtype": torch.float32,
                "low_cpu_mem_usage": True,
            }
        )

    base_model = AutoModelForCausalLM.from_pretrained(BASE_MODEL_ID, **load_kwargs)
    model = PeftModel.from_pretrained(
        base_model,
        FACT_ADAPTER_ID,
        adapter_name="fact",
        token=HF_TOKEN,
    )
    model.load_adapter(QA_ADAPTER_ID, adapter_name="qa", token=HF_TOKEN)
    model.eval()
    return tokenizer, model


tokenizer, model = load_models()
device = next(model.parameters()).device


def get_stop_ids(tok) -> list[int]:
    im_end_id = tok.convert_tokens_to_ids("<|im_end|>")
    stop_ids = [tok.eos_token_id]
    if (
        im_end_id is not None
        and im_end_id != tok.unk_token_id
        and im_end_id not in stop_ids
    ):
        stop_ids.append(im_end_id)
    return stop_ids


def generate_answer(task_id: str, messages: list[dict], extras: dict) -> dict:
    extras = extras or {}
    params = extras.get("params", {}) or {}
    task_id = str(task_id).upper()

    result = {"task": task_id, "output": None, "latency": None}
    error = None
    start = time.perf_counter()

    try:
        if not messages:
            raise ValueError("messages is required")

        adapter_name = "fact" if task_id == "LEGAL_FACT_EXTRACTION" else "qa"
        model.set_adapter(adapter_name)
        print(f"Running {task_id} with adapter={adapter_name}...")

        inputs = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        ).to(device)

        input_len = inputs["input_ids"].shape[1]
        temperature = float(params.get("temperature", 0.2))
        do_sample = temperature > 0

        generate_kwargs = {
            **inputs,
            "max_new_tokens": int(params.get("max_new_tokens", 1024)),
            "do_sample": do_sample,
            "eos_token_id": get_stop_ids(tokenizer),
            "pad_token_id": tokenizer.pad_token_id,
            "use_cache": True,
            "repetition_penalty": float(params.get("repetition_penalty", 1.0)),
        }
        if do_sample:
            generate_kwargs.update(
                {
                    "temperature": temperature,
                    "top_p": float(params.get("top_p", 0.9)),
                    "top_k": int(params.get("top_k", 20)),
                }
            )
            if "min_p" in params:
                generate_kwargs["min_p"] = float(params["min_p"])

        with torch.inference_mode():
            outputs = model.generate(**generate_kwargs)

        raw = tokenizer.decode(
            outputs[0][input_len:],
            skip_special_tokens=True,
        ).strip()
        result = {"task": task_id, "output": raw}
    except Exception as exc:
        print(f"Error occurred while processing task {task_id}: {exc}")
        error = str(exc)
    finally:
        elapsed_time = time.perf_counter() - start
        print(f"Task {task_id} completed in {elapsed_time:.4f} seconds.")
        result["latency"] = elapsed_time

    return {
        "success": error is None,
        "result": result,
        "message": error if error else "Task completed successfully.",
        "error": error,
    }


def _generate_answer_api(payload):
    payload = json.loads(payload) if isinstance(payload, str) else payload
    payload = payload or {}
    task_id = (
        payload.get("task_id") or payload.get("tsk_id") or "LEGAL_QUESTION_ANSWERING"
    )
    messages = payload.get("messages", [])
    extras = payload.get("extras", {})
    return generate_answer(task_id=task_id, messages=messages, extras=extras)


DEFAULT_PAYLOAD = json.dumps(
    {
        "task_id": "LEGAL_QUESTION_ANSWERING",
        "messages": [
            {
                "role": "system",
                "content": "Bạn là chuyên gia / luật sư pháp lý Việt Nam có nhiều kinh nghiệm hỏi đáp pháp luật. Trả lời ngắn gọn súc tích.",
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
)


with gr.Blocks(title="Legal AI - Gradio Colab") as demo:
    gr.Markdown("# Legal AI - Gradio Colab")
    gr.Markdown(
        f"Base: `{BASE_MODEL_ID}` | Fact: `{FACT_ADAPTER_ID}` | QA: `{QA_ADAPTER_ID}` | Device: `{device}`"
    )

    with gr.Tab("Legal Generation"):
        payload = gr.Textbox(label="Payload JSON", lines=20, value=DEFAULT_PAYLOAD)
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
        share=SHARE,
        server_name="0.0.0.0",
        server_port=PORT,
        ssr_mode=False,
    )
