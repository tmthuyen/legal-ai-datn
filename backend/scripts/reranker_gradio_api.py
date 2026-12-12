"""
python scripts/reranker_gradio_api.py
"""

import json
import time

from gradio_client import Client

client = Client("tmtdev/bge-reranker-v2-m3-api")


tests = [
    {
        "row_id": "ba5758cf551a8306:original",
        "source_id": "ba5758cf551a8306",
        "variant_index": 0,
        "row_type": "original",
        "article_id": "BLDS_2015_D117",
        "split": "test",
        "qa_type": "scenario",
        "category": "Dân sự",
        "source": "synthetic",
        "question": "Đông Nam muốn thiết lập một văn bản thỏa thuận mua bán ô tô cũ với Mai Thị Ngọc. Cả hai đều có năng lực hành vi dân sự phù hợp, hoàn toàn tự nguyện, mục đích và nội dung thỏa thuận không vi phạm điều cấm của luật và không trái đạo đức xã hội. Văn bản được lập thành văn bản giấy chữ ký tay mà không công chứng, tuy nhiên pháp luật không bắt buộc loại giao dịch này phải lập thành văn bản công chứng. Giao dịch này có đáp ứng đủ điều kiện có hiệu lực không?",
        "answers": {
            "original": 'Theo Điều 117 Bộ luật Dân sự 2015 [1], quy định:\n"Điều kiện có hiệu lực của giao dịch dân sự\nKhoản 1. Giao dịch dân sự có hiệu lực khi có đủ các điều kiện sau đây:\nĐiểm a) Chủ thể có năng lực pháp luật dân sự, năng lực hành vi dân sự phù hợp với giao dịch dân sự được xác lập;\nĐiểm b) Chủ thể tham gia giao dịch dân sự hoàn toàn tự nguyện;\nĐiểm c) Mục đích và nội dung của giao dịch dân sự không vi phạm điều cấm của luật, không trái đạo đức xã hội.\nKhoản 2. Hình thức của giao dịch dân sự là điều kiện có hiệu lực của giao dịch dân sự trong trường hợp luật có quy định."\n\nĐông Nam và Mai Thị Ngọc xác lập thỏa thuận mua bán ô tô cũ. Khoản 1 quy định: "Giao dịch dân sự có hiệu lực khi có đủ các điều kiện sau đây:" [2]. Điểm a quy định: "Chủ thể có năng lực pháp luật dân sự, năng lực hành vi dân sự phù hợp với giao dịch dân sự được xác lập;" [3]; Đông Nam và Mai Thị Ngọc đều có năng lực hành vi dân sự phù hợp nên đáp ứng điều kiện này. Điểm b quy định: "Chủ thể tham gia giao dịch dân sự hoàn toàn tự nguyện;" [4]; cả hai hoàn toàn tự nguyện nên đáp ứng điều kiện này. Điểm c quy định: "Mục đích và nội dung của giao dịch dân sự không vi phạm điều cấm của luật, không trái đạo đức xã hội." [5]; mục đích và nội dung thỏa thuận không vi phạm điều cấm của luật và không trái đạo đức xã hội nên đáp ứng điều kiện này. Khoản 2 quy định: "Hình thức của giao dịch dân sự là điều kiện có hiệu lực của giao dịch dân sự trong trường hợp luật có quy định." [6]; pháp luật không bắt buộc loại giao dịch này phải công chứng nên hình thức văn bản chữ ký tay đáp ứng điều kiện về hình thức. Kết luận: Giao dịch dân sự giữa Đông Nam và Mai Thị Ngọc có đủ điều kiện có hiệu lực.',
            "with_verification": None,
        },
        "relevant_documents": [
            {"document_id": "BLDS_2015", "document_name": "Bộ luật Dân sự 2015"}
        ],
        "relevant_laws": [
            {
                "citation_id": 1,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117",
                "citation": "Điều 117 Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": None,
                    "point": None,
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Điều kiện có hiệu lực của giao dịch dân sự\nKhoản 1. Giao dịch dân sự có hiệu lực khi có đủ các điều kiện sau đây:\nĐiểm a) Chủ thể có năng lực pháp luật dân sự, năng lực hành vi dân sự phù hợp với giao dịch dân sự được xác lập;\nĐiểm b) Chủ thể tham gia giao dịch dân sự hoàn toàn tự nguyện;\nĐiểm c) Mục đích và nội dung của giao dịch dân sự không vi phạm điều cấm của luật, không trái đạo đức xã hội.\nKhoản 2. Hình thức của giao dịch dân sự là điều kiện có hiệu lực của giao dịch dân sự trong trường hợp luật có quy định.",
            },
            {
                "citation_id": 2,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117_K1",
                "citation": "Khoản 1 Điều 117 Chương VIII Phần thứ nhất của Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": "1",
                    "point": None,
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Giao dịch dân sự có hiệu lực khi có đủ các điều kiện sau đây:",
            },
            {
                "citation_id": 3,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117_K1_DIEM_A",
                "citation": "Điểm a Khoản 1 Điều 117 Chương VIII Phần thứ nhất của Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": "1",
                    "point": "a",
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Chủ thể có năng lực pháp luật dân sự, năng lực hành vi dân sự phù hợp với giao dịch dân sự được xác lập;",
            },
            {
                "citation_id": 4,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117_K1_DIEM_B",
                "citation": "Điểm b Khoản 1 Điều 117 Chương VIII Phần thứ nhất của Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": "1",
                    "point": "b",
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Chủ thể tham gia giao dịch dân sự hoàn toàn tự nguyện;",
            },
            {
                "citation_id": 5,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117_K1_DIEM_C",
                "citation": "Điểm c Khoản 1 Điều 117 Chương VIII Phần thứ nhất của Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": "1",
                    "point": "c",
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Mục đích và nội dung của giao dịch dân sự không vi phạm điều cấm của luật, không trái đạo đức xã hội.",
            },
            {
                "citation_id": 6,
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "node_id": "BLDS_2015_D117_K2",
                "citation": "Khoản 2 Điều 117 Chương VIII Phần thứ nhất của Bộ luật Dân sự 2015",
                "hierarchy": {
                    "article": "117",
                    "clause": "2",
                    "point": None,
                    "section": None,
                    "subsection": None,
                    "part": "thứ nhất",
                    "chapter": "VIII",
                },
                "content": "Hình thức của giao dịch dân sự là điều kiện có hiệu lực của giao dịch dân sự trong trường hợp luật có quy định.",
            },
        ],
    },
]


def call_reranker_api(
    query: str, texts: list[str], api_name: str | None
) -> list[float]:
    """
    Call the reranker API to get scores for the given query and texts.

    Args:
        query (str): The query
        texts (list[str]): A list of texts to be reranked.

    Returns:
        list[float]: A list of scores corresponding to the texts.
    """
    scores = client.predict(
        query=query,
        texts=json.dumps(texts),
        api_name=api_name or "/rerank",
    )
    return scores


ouput = call_reranker_api(
    query="Quy định xử phạt nồng độ cồn",
    texts=[
        "Mức phạt nồng độ cồn đối với xe máy năm 2026...",
        "Hướng dẫn nấu phở bò truyền thống...",
    ],
    api_name="/rerank",
)
print(
    f"Reranker Scores: {json.dumps(ouput, ensure_ascii=False, indent=2)}"
)  # Ví dụ: [0.9821, 0.0012]


for test in tests:

    start = time.perf_counter()

    question = test["question"]
    relevant_laws = test["relevant_laws"]

    texts = [law["content"] for law in relevant_laws]

    print(f"Question: {question}")
    print(
        f"Relevant Laws (Length: {len(texts)}): {json.dumps(texts, ensure_ascii=False, indent=2)}\n"
    )

    # Call the reranker API
    output = call_reranker_api(
        query=question,
        texts=texts,
        api_name="/rerank",
    )
    print(f"Reranker Scores: {json.dumps(output, ensure_ascii=False, indent=2)}\n")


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
#         gr.Textbox(label="Input"),
#         gr.Textbox(label="Texts JSON")
#     ],
#     outputs=gr.JSON(label="Scores"),
#     api_name="rerank"
# )

# if __name__ == "__main__":
#     demo.launch()
