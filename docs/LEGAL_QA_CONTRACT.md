# Contract format dataset Legal QA

# Legal QA

```json
{
  "id": "QA_000001",
  "question": "Anh Nam là nam giới, 19 tuổi. Chị Lan là nữ giới, 17 tuổi. Hai người tự nguyện muốn kết hôn. Hai người có đủ điều kiện kết hôn không?",

  "relevant_documents": ["Luật Hôn nhân và gia đình 2014"],

  "relevant_laws": [
    {
      "law_id": "LHNGD2014_D8_K1_DA",
      "document_name": "Luật Hôn nhân và gia đình 2014",
      "article": 8,
      "clause": 1,
      "point": "a",
      "text": "Nam từ đủ 20 tuổi trở lên, nữ từ đủ 18 tuổi trở lên;"
    },
    {
      "law_id": "LHNGD2014_D8_K1_DB",
      "document_name": "Luật Hôn nhân và gia đình 2014",
      "article": 8,
      "clause": 1,
      "point": "b",
      "text": "Việc kết hôn do nam và nữ tự nguyện quyết định;"
    }
  ],

  "gold_answer": {
    "legal_basis": "Theo điểm a khoản 1 Điều 8 Luật Hôn nhân và gia đình 2014, nam phải từ đủ 20 tuổi trở lên và nữ phải từ đủ 18 tuổi trở lên [1]. Việc kết hôn phải do nam và nữ tự nguyện quyết định [2].",

    "analysis": "Anh Nam 19 tuổi và chị Lan 17 tuổi nên cả hai chưa đáp ứng điều kiện về độ tuổi kết hôn [1]. Mặc dù hai người đáp ứng điều kiện về sự tự nguyện [2], điều kiện về độ tuổi vẫn chưa được đáp ứng [1].",

    "conclusion": "Anh Nam và chị Lan chưa đủ điều kiện kết hôn do không đáp ứng điều kiện về độ tuổi theo điểm a khoản 1 Điều 8 Luật Hôn nhân và gia đình 2014 [1]."
  },

  "gold_citations": [
    {
      "citation_id": 1,
      "law_id": "LHNGD2014_D8_K1_DA"
    },
    {
      "citation_id": 2,
      "law_id": "LHNGD2014_D8_K1_DB"
    }
  ]
}
```

# Các phương pháp suy luận

## LLM fine-tuning

- Direct Answer: Trả lời trực tiếp câu hỏi dựa trên kiến thức pháp luật mà không cần trích dẫn văn bản pháp luật.

- Cot (Chain of Thought): Trả lời câu hỏi bằng cách trình bày các bước suy luận logic dựa trên kiến thức pháp luật, có thể trích dẫn văn bản pháp luật để hỗ trợ lập luận.

- Sylogism: Trả lời câu hỏi bằng cách sử dụng các tiền đề pháp luật để suy ra kết luận, có thể trích dẫn văn bản pháp luật để hỗ trợ lập luận.

- Proposed Method: Suy luận tam đoạn luận kết hợp kiểm chứng facts và rules, giảm ảo giác

## RAG + LLM API (Gemini, OpenAI, Anthropic, v.v.)
