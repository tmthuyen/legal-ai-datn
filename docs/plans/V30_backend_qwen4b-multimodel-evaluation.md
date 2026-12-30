# V30 — So sánh model Qwen 4B và adapter V5

> Trạng thái: **Đang triển khai**
> Người thực hiện: agent
> Cập nhật: 2026-12-30 11:29
> Module liên quan: `backend/src/eval/multitask_model_comparison.py`, `backend/src/utils/file_util.py`, `backend/tests/unit/test_multitask_model_comparison.py`, `backend/tests/unit/utils/test_file_util.py`, `backend/notebooks/15_Qwen4B_Model_Comparison_V5.ipynb`
> Phạm vi: Tạo luồng đánh giá cùng split `test` cho QA thường và QA có kiểm chứng; chạy lần lượt các model Qwen 4B được cấu hình, gồm base V5 và adapter V5; ghi prediction có thể resume và tổng hợp metrics/pairwise theo từng task.

## 1. Mục tiêu

So sánh base `Qwen/Qwen3-4B-Instruct-2507`, adapter `tmtdev/Qwen3-4B-Instruct-2507-Legal-Multitask-V5` và các model Qwen 4B khác do người dùng thêm vào registry. Mọi model nhận cùng các message đầu vào và cùng row thuộc split test; adapter V5 được nạp trên base model tương ứng. Từng model được nạp rồi giải phóng trước model tiếp theo để giới hạn mức dùng GPU.

Kết quả ghi JSONL riêng theo model, cho phép tiếp tục run trên cùng thư mục; báo cáo tách `LEGAL_QUESTION_ANSWERING` và `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`, có các chỉ số độ tương đồng văn bản và so sánh ghép cặp theo row.

## 2. Phạm vi và quyết định

- Chỉ đánh giá hai task QA mà notebook V5 giữ lại; không đưa `LEGAL_FACT_EXTRACTION` vào.
- Giữ nguyên row test, nội dung messages, thứ tự và tham số sinh giữa các model. Mỗi model sử dụng tokenizer/chat template riêng; base và adapter dùng cùng tokenizer của base.
- Dùng sinh deterministic (`do_sample=False`) và giới hạn tổng token theo cấu hình V5; model load 4-bit để chạy tuần tự trên GPU Colab.
- Báo cáo exact match, token F1, ROUGE-L, tỷ lệ output rỗng và latency; đây là chỉ số so khớp văn bản, không được diễn giải là đánh giá độ đúng pháp lý.
- Không điền ID model chưa được cung cấp; registry có sẵn cấu trúc để người dùng thêm các model khác.
- Không lưu token Hugging Face hoặc thông tin xác thực vào artifact.

## 3. Công việc

1. **Kiểm thử trước** — thêm test cho lọc task/prompt, metrics tách theo task, pairwise theo row và resume; chạy xác nhận RED.
2. **Service đánh giá** — triển khai runner trong `src/eval`, backend Transformers/PEFT load tuần tự, lưu checkpoint JSONL qua `FileUtil`, và tổng hợp báo cáo.
3. **Notebook** — tạo notebook V5-compatible chỉ cấu hình dataset/model/runtime và gọi service; làm rõ cách thêm model ID.
4. **Xác minh** — chạy test mới và suite phù hợp; kiểm tra cấu trúc JSON notebook cùng smoke test runner bằng backend giả, không tải model thật.

## 4. Trạng thái thực hiện

- Kế hoạch và phạm vi: hoàn tất.
- Kiểm thử, service, notebook, xác minh: đang chờ triển khai.
