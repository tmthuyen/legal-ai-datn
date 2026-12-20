import spaces
import gradio as gr
import json
import time
import torch
from sentence_transformers import CrossEncoder

MODEL_NAME = "BAAI/bge-reranker-v2-m3"

model = CrossEncoder(
    MODEL_NAME,
    max_length=1024,
    device="cpu"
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
        # Get original logits, without sigmoid
        logits = model.predict(
            pairs,
            activation_fn=torch.nn.Identity(),
            show_progress_bar=False
        )

        logits = torch.tensor(logits, dtype=torch.float32)

        # Convert logits to relevance scores
        scores = torch.sigmoid(logits).tolist()

    results = [
        {
            "text": doc,
            "raw_logit": round(float(logit), 6),
            "score": round(float(score), 6)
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
            "max_score": max(scores)
        }
    }


demo = gr.Interface(
    fn=rerank_documents,
    inputs=[
        gr.Textbox(
            label="Input",
            value="Đông Nam muốn thiết lập một văn bản thỏa thuận mua bán ô tô cũ với Mai Thị Ngọc."
        ),
        gr.Textbox(
            label="Texts JSON",
            lines=5,
            value=json.dumps([
                "Điều kiện có hiệu lực của giao dịch dân sự: Chủ thể có năng lực hành vi dân sự, hoàn toàn tự nguyện.",
                "Hướng dẫn cách làm bánh mì Việt Nam giòn ngon tại nhà."
            ], ensure_ascii=False, indent=2)
        )
    ],
    outputs=gr.JSON(label="Reranking Results"),
    api_name="rerank",
    title="BAAI BGE Reranker v2 M3"
)

if __name__ == "__main__":
    demo.launch()


# import spaces
# import json
# import gradio as gr
# from FlagEmbedding import FlagReranker

# # use_fp16=False bắt buộc chạy float32 chuẩn của chính tác giả BAAI
# reranker = FlagReranker("BAAI/bge-reranker-v2-m3", use_fp16=False)

# def rerank_documents(input: str, texts: str):
#     print("DEBUG input:", repr(input[:50]))
#     print("DEBUG texts:", repr(texts[:100]))

#     if not input or not texts:
#         return []

#     texts_obj = json.loads(texts)
#     if not texts_obj:
#         return []

#     pairs = [[str(input), str(text)] for text in texts_obj]
#     # normalize=True trả về điểm chuẩn từ 0 đến 1
#     scores = reranker.compute_score(pairs, normalize=True)

#     # Nếu chỉ có 1 cặp, compute_score trả về float thay vì list
#     if isinstance(scores, float):
#         return [scores]
#     return scores

# demo = gr.Interface(
#     fn=rerank_documents,
#     inputs=[
#         gr.Textbox(
#             label="Input",
#             value="Đông Nam muốn thiết lập một văn bản thỏa thuận mua bán ô tô cũ với Mai Thị Ngọc."
#         ),
#         gr.Textbox(
#             label="Texts JSON",
#             lines=5,
#             value=json.dumps([
#                 "Điều kiện có hiệu lực của giao dịch dân sự: Chủ thể có năng lực hành vi dân sự, hoàn toàn tự nguyện.",
#                 "Hướng dẫn cách làm bánh mì Việt Nam giòn ngon tại nhà."
#             ], ensure_ascii=False, indent=2)
#         )
#     ],
#     outputs=gr.JSON(label="Scores"),
#     api_name="rerank"
# )

# if __name__ == "__main__":
#     demo.launch()
