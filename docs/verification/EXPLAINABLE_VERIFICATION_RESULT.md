Trong đồ án Legal AI của bạn, bài toán này chính là **Natural Language Explanation Generation từ kết quả suy luận ký hiệu (Symbolic Reasoning Results)**.

Điểm quan trọng: **LLM không nên tự suy luận lại từ đầu hoặc tự quyết định đúng/sai. LLM nhận kết quả kiểm chứng từ Rule Engine và chuyển nó thành lời giải thích pháp lý tự nhiên, có căn cứ.**

Bạn nên tách thành hai giai đoạn:

1. **Verification:** Rule Engine xác định predicate nào thỏa mãn, không thỏa mãn, thiếu dữ kiện; rule nào được áp dụng.
2. **Explanation Generation:** LLM diễn giải kết quả đó thành lập luận pháp lý dễ hiểu, có trích dẫn và chỉ rõ mối liên hệ giữa tình tiết với quy định.

Đây là hướng tiếp cận phù hợp với kiến trúc Neuro-Symbolic: phần ký hiệu chịu trách nhiệm kiểm chứng, phần ngôn ngữ chịu trách nhiệm giải thích.

## **1. Các nghiên cứu liên quan và cách họ thực hiện**

Có một số nghiên cứu khá sát với bài toán của bạn. Tôi chia thành ba hướng.

### **1.1. Faithful Chain-of-Thought Reasoning (2023)**

[Faithful Chain-of-Thought Reasoning – arXiv 2301.13379](https://arxiv.org/abs/2301.13379?utm_source=chatgpt.com)

**Ý tưởng:** Không để LLM tự tạo toàn bộ chuỗi suy luận bằng ngôn ngữ tự nhiên.

Họ chia thành hai giai đoạn:

1. Translation: LLM chuyển đầu vào thành biểu diễn suy luận có cấu trúc.
2. Problem Solving: Bộ giải quyết định thực hiện suy luận trên biểu diễn đó.

Kết quả được sinh từ bộ giải quyết định, do đó lời giải thích có thể gắn với chuỗi suy luận thực tế.

**Áp dụng:** Rule Engine của bạn tạo ra kết quả kiểm chứng; LLM chuyển kết quả đó thành giải thích tự nhiên.

### **1.2. NELLIE – IJCAI 2024**

[NELLIE: A Neuro-Symbolic Inference Engine for Grounded, Compositional, and Explainable Reasoning](https://www.ijcai.org/proceedings/2024/399?utm_source=chatgpt.com)

NELLIE tập trung vào việc tạo ra các *proof trees* có thể diễn giải được.

Thay vì chỉ trả về đáp án, hệ thống xây dựng cây chứng minh thể hiện:

- Những dữ kiện nào được sử dụng.
- Những quy tắc nào được áp dụng.
- Các bước suy luận dẫn đến kết luận.

Điểm đáng chú ý là lời giải thích phải được grounding vào dữ liệu và bằng chứng, thay vì chỉ dựa vào Chain-of-Thought do LLM tự sinh.

**Áp dụng:** Bạn có thể tạo một cây suy luận từ Facts → Predicates → Rules → Conclusion trước khi đưa cho LLM.

### **1.3. Explainable Rule Application via Structured Prompting (2025)**

[Explainable Rule Application via Structured Prompting: A Neural-Symbolic Approach](https://www.sciencedirect.com/science/article/pii/S1877050925030108?utm_source=chatgpt.com)

Đây là nghiên cứu khá sát với hướng triển khai của bạn.

Họ chia quá trình thành ba bước:

1. Entity Identification.
2. Property Extraction.
3. Symbolic Rule Application.

Họ đánh giá trên LegalBench – bài toán hearsay determination.

Kết quả được báo cáo:

- o1 đạt F1 = 0.929.
- o3-mini đạt F1 = 0.867.

Điểm quan trọng: Tách việc nhận diện thông tin, xác định thuộc tính và áp dụng quy tắc giúp việc kiểm chứng có cấu trúc hơn.

### **1.4. Executable Explanation Traces for Legal LLM Predictions (2026)**

[Executable Explanation Traces for Legal LLM Predictions via Retrieval-Augmented Codification](https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2026.1905145/full?utm_source=chatgpt.com)

Đây là hướng nghiên cứu rất đáng chú ý.

Thay vì chỉ sinh lời giải thích bằng văn bản, tác giả tạo ra một *executable trace* ghi lại:

- Tài liệu pháp luật được truy xuất.
- Facts và predicates được xác định.
- Các điều kiện được kiểm tra.
- Những nhánh logic được thực thi.
- Kết quả cuối cùng.

Điểm quan trọng: Lời giải thích không chỉ cần nghe hợp lý mà còn phải truy vết được quá trình tạo ra kết luận.

## **2. Áp dụng vào Legal AI của bạn như thế nào?**

Tôi đề xuất bổ sung một tầng trung gian: **Reasoning Trace / Explanation Evidence**.

Không nên đưa trực tiếp kết quả predicates và rules thô vào LLM.

Kiến trúc:

**Facts**

Các tình tiết được trích xuất từ tình huống

**Fact Predicates**

Biểu diễn tình tiết thành các thuộc tính pháp lý

**Rule Engine Verification**

Kiểm tra điều kiện, ngoại lệ và trạng thái áp dụng

**Reasoning Trace**

Ghi nhận facts → conditions → rules → conclusion, kèm bằng chứng và kết quả kiểm tra

**LLM Explanation Generation**

Chuyển trace thành lập luận pháp lý bằng ngôn ngữ tự nhiên

**Natural Language Legal Explanation**

Lập luận, căn cứ, tình tiết đối chiếu và kết luận

### **Ví dụ thực tế: Điều 117 khoản 1 BLDS 2015**

Giả sử tình huống: Một người bị đe dọa và buộc phải ký hợp đồng.

**Bước 1. Kết quả Rule Engine**

Đây là dữ liệu minh họa:

```
{
  "rule_id": "BLDS_D117_K1",
  "conditions": [
    {
      "predicate": "subject.capacity",
      "status": "SATISFIED"
    },
    {
      "predicate": "transaction.voluntariness",
      "status": "NOT_SATISFIED",
      "evidence": "Bị đe dọa, buộc phải ký"
    },
    {
      "predicate": "transaction.content_legal",
      "status": "SATISFIED"
    }
  ],
  "conclusion": "REQUIREMENT_NOT_MET"
}
```

**Bước 2. Reasoning Trace**

Chuyển kết quả kiểm chứng thành một cấu trúc có ý nghĩa:

```
{
  "rule": {
    "citation": "Điều 117 khoản 1 BLDS 2015",
    "requirement": "Giao dịch dân sự có hiệu lực khi đáp ứng đủ các điều kiện tại khoản 1"
  },
  "reasoning_steps": [
    {
      "condition": "Năng lực chủ thể",
      "fact": "Các bên có năng lực phù hợp",
      "result": "SATISFIED"
    },
    {
      "condition": "Tính tự nguyện",
      "fact": "Một bên bị đe dọa và buộc phải ký",
      "result": "NOT_SATISFIED"
    },
    {
      "condition": "Mục đích và nội dung",
      "fact": "Không vi phạm điều cấm của luật",
      "result": "SATISFIED"
    }
  ],
  "conclusion": "REQUIREMENT_NOT_MET"
}
```

**Bước 3. LLM diễn giải**

LLM nhận Reasoning Trace và sinh:

> Theo khoản 1 Điều 117 Bộ luật Dân sự 2015, giao dịch dân sự có hiệu lực khi đáp ứng đầy đủ các điều kiện về chủ thể, tính tự nguyện và mục đích, nội dung của giao dịch.
>
> Đối chiếu với tình huống, điều kiện về năng lực chủ thể được đáp ứng. Tuy nhiên, điều kiện về tính tự nguyện không được bảo đảm vì một bên bị đe dọa và buộc phải ký kết hợp đồng. Đây là tình tiết ảnh hưởng trực tiếp đến điều kiện tự nguyện khi xác lập giao dịch.
>
> Đối với điều kiện về mục đích và nội dung, dữ kiện hiện có cho thấy điều kiện này được đáp ứng.
>
> Như vậy, giao dịch chưa đáp ứng đầy đủ các điều kiện có hiệu lực theo khoản 1 Điều 117 BLDS 2015. Cần xem xét thêm quy định tại Điều 127 BLDS 2015 về giao dịch dân sự được xác lập do bị đe dọa, cưỡng ép để đánh giá căn cứ yêu cầu tuyên bố giao dịch vô hiệu.

Lưu ý: Đây là kết quả diễn giải minh họa, không phải kết luận pháp lý hoàn chỉnh. Việc bị đe dọa cần được đối chiếu với các dấu hiệu cụ thể của Điều 127 và chứng cứ tương ứng.

## **3. Prompt cho LLM nên thiết kế như thế nào?**

Tôi không khuyến nghị chỉ dùng một prompt kiểu "Hãy giải thích kết quả sau".

Nên định nghĩa rõ vai trò của LLM:

**Input**

- Legal provision: Nội dung điều luật.
- Facts: Tình tiết thực tế.
- Predicate results: Kết quả kiểm chứng.
- Rule results: Quy tắc được áp dụng.
- Reasoning trace: Các bước suy luận đã thực thi.

**Instructions**

1. Giải thích từng điều kiện pháp lý bằng ngôn ngữ tự nhiên.
2. Liên kết điều kiện với tình tiết thực tế tương ứng.
3. Giải thích tại sao điều kiện được hoặc không được thỏa mãn.
4. Nêu rõ điều kiện còn thiếu dữ kiện.
5. Giải thích ảnh hưởng của từng điều kiện đến kết luận.
6. Chỉ sử dụng căn cứ pháp lý và dữ kiện được cung cấp.
7. Không tự bổ sung tình tiết hoặc tạo ra căn cứ pháp lý mới.

**Output**

- Legal Issue
- Applicable Legal Provision
- Fact-to-Condition Mapping
- Legal Analysis
- Counterexample / Exception
- Conclusion
- Legal Citations

## **4. Làm sao đảm bảo LLM không bịa lời giải thích?**

Đây là vấn đề quan trọng nhất.

Bạn cần phân biệt ba loại kiểm chứng:

| Kiểm chứng               | Mục đích                                                          |
| ------------------------ | ----------------------------------------------------------------- |
| Predicate verification   | Kiểm tra tình tiết có thỏa mãn điều kiện không                    |
| Rule verification        | Kiểm tra quy tắc có được áp dụng hợp lệ không                     |
| Explanation verification | Kiểm tra lời giải thích có phản ánh đúng kết quả kiểm chứng không |

Đặc biệt, Explanation Verification nên kiểm tra:

- Có giải thích đầy đủ các điều kiện trong rule không?
- Có diễn giải ngược trạng thái predicate không?
- Có tình tiết nào không tồn tại trong Facts không?
- Có trích dẫn điều luật không tồn tại trong Evidence không?
- Có đưa ra kết luận mạnh hơn những gì Rule Engine cho phép không?

Bạn có thể dùng một LLM khác để kiểm tra ngôn ngữ, nhưng các điều kiện logic và tính hợp lệ của kết luận nên được kiểm tra bằng chương trình xác định.

## **5. Hướng tôi khuyến nghị cho đồ án**

Không cần tạo thêm một mô hình AI chuyên giải thích hoặc fine-tune ngay.

Nên triển khai theo thứ tự:

1. Xây dựng Reasoning Trace từ kết quả Predicate và Rule Engine.
2. Dùng LLM hiện tại để sinh Natural Language Explanation từ Trace.
3. Kiểm tra tính nhất quán giữa lời giải thích và Trace.
4. Đánh giá chất lượng giải thích bằng bộ dữ liệu có đáp án tham chiếu và đánh giá của người có chuyên môn pháp lý.

Các nghiên cứu nên ưu tiên đọc:

| Nghiên cứu                           | Nội dung nên học                          |
| ------------------------------------ | ----------------------------------------- |
| Faithful CoT (2023)                  | Tách suy luận ký hiệu khỏi diễn giải      |
| NELLIE (IJCAI 2024)                  | Proof Tree và giải thích có grounding     |
| Structured Prompting (2025)          | Phân rã và áp dụng quy tắc                |
| Executable Explanation Traces (2026) | Truy vết và kiểm chứng quá trình lập luận |

**Một điểm cần phân biệt:** Reasoning Trace là kết quả suy luận có cấu trúc; Natural Language Explanation là cách trình bày kết quả đó cho con người. Hai thứ này không nên bị đồng nhất.

Theo tôi, đây là hướng phù hợp nhất với đề tài của bạn: không để LLM tự nghĩ ra lập luận pháp lý, mà để LLM diễn đạt lại một lập luận đã được kiểm chứng và có thể truy vết.