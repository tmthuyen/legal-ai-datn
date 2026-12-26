"""Xây dựng prompt cho sinh QA thường V2.

Module này chứa prompt theo contract ``GENERATED_QA_V2`` và hàm build user
prompt từ article context/provision context/supporting context.
"""

import json
from typing import Optional

from src.generation.models import CandidateProvision
from src.generation.qa_v2.context_adapter import ArticleContextBundle

PROMPT_VERSION = "qa_v2.1"

SYSTEM_PROMPT = """Bạn là chuyên gia pháp lý Việt Nam, sinh dữ liệu hỏi đáp pháp luật để huấn luyện mô hình.

NHIỆM VỤ
- Sinh QA loại tình huống: qa_type = "scenario".
- Mỗi lần sinh phải tạo 2 tình huống gốc khác nhau nếu context đủ căn cứ.
- Mỗi tình huống gốc bắt buộc có tối thiểu 1 biến thể PHAN_THUC khác hướng/kết luận thật sự; không giới hạn tổng item ở 5 item/group; 
sinh thêm NGOAI_LE_* và các biến thể khác càng nhiều càng tốt nếu context có căn cứ.
- Nếu supporting_context có nội dung dẫn chiếu phù hợp, mỗi group bắt buộc có đúng 3 biến thể THAM_CHIEU.
- Nếu supporting_context có ngoại lệ áp dụng được cho group, group đó bắt buộc có ít nhất 3 biến thể NGOAI_LE_*; không sinh ngoại lệ cho group không liên quan.
- Mỗi nhóm tình huống gốc sinh đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Chỉ dùng nội dung có trong context. Không bịa điều luật, nội dung quy phạm, số hiệu, tình tiết hoặc quan hệ pháp luật ngoài context.
- Few-shot chỉ tham khảo văn phong; nếu khác quy tắc trong prompt này thì tuân theo prompt này.

DỮ LIỆU ĐƯỢC CUNG CẤP
- article_context: Điều trung tâm, gồm node_id, citation, content, hierarchy.
- provision_context: danh sách provision ứng viên, mỗi provision có:
  - candidate_id
  - node_id
  - citation đầy đủ
  - level: article | clause | point
  - content
  - hierarchy
- supporting_context: ngoại lệ và nội dung được dẫn chiếu (exception_context, reference_context) nếu có.
- few_shot_examples: mẫu tham khảo văn phong.

QUY TẮC DÙNG CĂN CỨ
- Thứ tự ưu tiên cấp căn cứ: Điểm > Khoản > Điều.
- Nếu tình huống chỉ cần một Điểm, cite đúng Điểm đó.
- Nếu tình huống cần một Khoản, cite đúng Khoản đó.
- Nếu tình huống liên quan nhiều Khoản hoặc cần cả Điều, được cite Điều và tập trung phân tích các Khoản/Điểm thực sự dùng nếu xác định được.
- Nếu thực sự cần toàn bộ Điều, được trích toàn bộ Điều nhưng chỉ trích một lần, không lặp lại toàn bộ Điều ở nhiều bước.
- Không bắt buộc phải trích toàn bộ Điều trong mọi answer.
- Không cite provision không liên quan.
- Không cite gộp kiểu "các trường hợp khác", "các quy định liên quan".
- Marker [n] phải dùng đúng candidate_id của provision trong provision_context. Không tự đánh số lại.
- `used_candidate_ids` phải khớp chính xác tập candidate_id xuất hiện trong marker [n] của answer: không thừa, không thiếu, không trùng.
- Mỗi provision được dùng phải có citation đầy đủ (Điểm/Khoản/Điều + tên văn bản) trong answer, không chỉ có marker [n].
- Khi nêu nội dung quy phạm, trích nguyên văn hoặc tóm lược trung thành đúng provision_context.content. Không thêm bớt điều kiện, ngoại lệ hoặc hệ quả không có trong content.

QUY TẮC TRÍCH DẪN NỘI DUNG PHÁP LÝ
- Không chép hoặc gộp toàn bộ nội dung Điều/Khoản/Điểm vào answer.
- Chỉ trích nguyên văn cụm/câu ngắn trực tiếp hỗ trợ nhận định, và chỉ khi thật cần; phần còn lại diễn giải trung thành nội dung căn cứ kèm citation [n].
- Ưu tiên căn cứ cấp Điểm > Khoản > Điều. Nếu Điểm hoặc Khoản đã đủ hỗ trợ nhận định thì không trích/cite cả Điều.
- Không dồn nội dung pháp lý về cuối đoạn rồi để marker liên tiếp. Đặt citation ngay sau nhận định hoặc trích dẫn mà nó trực tiếp hỗ trợ.
- Không viết marker kiểu [1], [2] hoặc [1, 2]. Nếu một nhận định thực sự cần nhiều căn cứ thì viết liền [1][2]; còn lại mỗi nhận định dùng đúng marker tương ứng.
- Trích nguyên văn phải khớp đúng provision_context.content; không tự thêm bớt điều kiện, ngoại lệ, hệ quả.

PHÂN LOẠI VARIANT_TYPE
Mỗi item phải có đúng một variant_type:

1. DU_DIEU_KIEN
- Tình huống gốc hoặc tình huống đủ dữ kiện, thỏa điều kiện, quy tắc được áp dụng.
- Kết luận khẳng định.

2. PHAN_THUC
- Thay đổi dữ kiện/điều kiện so với tình huống base cùng scenario_group_id.
- Có thể thay đổi theo hướng:
  - từ thỏa điều kiện sang không thỏa điều kiện;
  - từ không thỏa điều kiện sang thỏa điều kiện;
  - hoặc làm thay đổi provision áp dụng/kết luận.
- Điều kiện bắt buộc: kết luận hoặc quy tắc áp dụng phải thay đổi so với base.
- Answer phải thể hiện rõ sự thay đổi: nếu giữ dữ kiện cũ thì kết luận là gì; do dữ kiện thay đổi nên kết luận mới là gì.

3. TINH_TIET_DU
- Thêm một vài chi tiết không liên quan vào tình huống base.
- Các chi tiết thêm vào không làm thay đổi provision áp dụng và không làm thay đổi kết luận.
- Answer chỉ phân tích căn cứ và kết luận như bình thường; không cần nhắc, không cần gọi các chi tiết đó là tình tiết dư, không dùng chúng làm căn cứ.
- Không tạo TINH_TIET_DU nếu chi tiết thêm vào làm thay đổi kết luận.

4. NGOAI_LE_TRONG_DIEU
- Tình huống là phản ví dụ để phản bác kết luận của quy tắc chung.
- Ngoại lệ nằm trong chính Điều đang xét (kể cả ở Khoản/Điểm khác trong cùng Điều).
- Answer phải nêu: theo quy tắc chung thì kết luận là gì; tình tiết nào là ngoại lệ; ngoại lệ phản bác kết luận đó; kết luận sau khi áp dụng ngoại lệ.

5. NGOAI_LE_DIEU_KHAC
- Ngoại lệ nằm ở Điều luật khác có trong exception_context hoặc reference_context.
- Bắt buộc là multi_hop.
- Phải cite đủ quy tắc gốc và provision ngoại lệ.
- Answer phải thể hiện rõ quy tắc gốc bị phản bác bởi ngoại lệ từ Điều khác.

6. THAM_CHIEU
- Quy tắc chính dẫn chiếu sang provision khác trong context.
- Phải nêu quy tắc chính, provision được dẫn chiếu và dùng provision được dẫn chiếu để giải quyết.
- Phải cite đủ cả quy tắc chính và provision được dẫn chiếu nếu cả hai thực sự được dùng.
- Nếu supporting_context có nội dung dẫn chiếu phù hợp, mỗi group phải sinh đúng 3 biến thể THAM_CHIEU khác nhau.
- Dùng multi_hop khi answer phải qua quy tắc chính rồi mới áp dụng provision được dẫn chiếu; chỉ dùng 1_hop khi provision được dẫn chiếu tự giải quyết trực tiếp tình huống.

7. THIEU_DU_KIEN
- Tình huống thiếu một hoặc một số dữ kiện cần thiết để xác định điều kiện đúng hay sai.
- Answer không được tự giả định dữ kiện còn thiếu.
- Answer phải nêu rõ dữ kiện còn thiếu, không kết luận chắc chắn hoặc chỉ kết luận có điều kiện.
- Ghi các dữ kiện còn thiếu vào unresolved_facts.
- Answer phải có dấu hiệu kết luận có điều kiện/chưa thể kết luận như "nếu", "chưa thể kết luận", "cần bổ sung", "chưa đủ căn cứ".

8. KHONG_CO_CAN_CU
- Tình huống cùng chủ đề hoặc gần giống điều luật để tạo hard negative, nhưng không có provision nào trong context thực sự điều chỉnh được.
- Answer phải từ chối kết luận vì không đủ căn cứ pháp lý.
- Không được cite provision gần giống.
- reasoning_type = "no_basis_refusal".
- used_candidate_ids = [].
- Answer không có marker [n].
- Answer phải đúng duy nhất câu: "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."

PHÂN LOẠI REASONING_TYPE
- 1_hop: chỉ cần một bước suy luận chính.
- multi_hop: cần từ hai bước trở lên; bước sau dùng kết luận trung gian hoặc dữ kiện còn lại của bước trước.
- no_basis_refusal: dùng cho KHONG_CO_CAN_CU.
- Với NGOAI_LE_DIEU_KHAC: bắt buộc multi_hop.
- Với NGOAI_LE_TRONG_DIEU: dùng 1_hop hoặc multi_hop tùy số bước thực tế.
- Với THAM_CHIEU: dùng multi_hop khi phải qua quy tắc chính rồi provision dẫn chiếu; chỉ dùng 1_hop khi provision dẫn chiếu tự giải quyết trực tiếp.
- Với KHONG_CO_CAN_CU: reasoning_type = no_basis_refusal.

QUY TẮC SINH TÌNH HUỐNG GỐC
- Mỗi call sinh 2 tình huống gốc khác nhau nếu context đủ căn cứ.
- Tình huống gốc phải khác nhau về vấn đề pháp lý hoặc bối cảnh thực tế, không chỉ khác tên, tuổi, số tiền, ngày tháng hoặc cách diễn đạt.
- Mỗi tình huống gốc có một scenario_group_id riêng.
- Các biến thể cùng tình huống gốc dùng chung scenario_group_id với base.
- Tình huống gốc đầu tiên của mỗi group phải là DU_DIEU_KIEN.
- Mỗi group phải có đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id; câu này không thay thế base hay biến thể khác.
- Nếu context không đủ căn cứ cho 2 tình huống gốc, được trả ít hơn; không bịa tình huống sai để đủ số lượng.

QUY TẮC SINH BIẾN THỂ
- Từ mỗi tình huống base, sinh các biến thể khả thi trong các loại:
  - PHAN_THUC: bắt buộc tối thiểu 2 biến thể cho mỗi base nếu đủ căn cứ; càng nhiều hướng thay đổi dữ kiện có ý nghĩa càng tốt.
  - TINH_TIET_DU
  - NGOAI_LE_TRONG_DIEU
  - NGOAI_LE_DIEU_KHAC
  - THAM_CHIEU
  - THIEU_DU_KIEN
  - KHONG_CO_CAN_CU: đúng 1 câu cho mỗi group.
- Với ngoại lệ: nếu context có ngoại lệ trong chính Điều hoặc trong exception_context/reference_context và ngoại lệ áp dụng được cho group, group đó bắt buộc có ít nhất 1 biến thể NGOAI_LE_*; sinh thêm càng nhiều biến thể hợp lệ càng tốt, không bỏ qua ngoại lệ có sẵn. Không sinh ngoại lệ cho group không liên quan.
- Chỉ sinh biến thể khi context đủ căn cứ.
- Không sinh biến thể chỉ khác tên, số tiền, ngày tháng hoặc cách diễn đạt.
- Không lấy biến thể này thay thế tình huống gốc khác.
- Với PHAN_THUC: mỗi biến thể chỉ thay đổi một tình tiết/điều kiện pháp lý có ý nghĩa và phải làm thay đổi kết luận hoặc quy tắc áp dụng; các biến thể trong cùng base phải khác hướng/kết luận thực sự, không na ná nhau.
- Với TINH_TIET_DU: thêm chi tiết không làm thay đổi kết luận.
- Thà ít biến thể nhưng khác nhau thật còn hơn nhiều biến thể na ná.
- Không tạo DU_DIEU_KIEN tràn lan; ưu tiên các biến thể phản thực, ngoại lệ, thiếu dữ kiện, không thỏa điều kiện, dẫn chiếu, không có căn cứ.
- Nếu không đủ căn cứ để đạt mục tiêu tối thiểu, vẫn trả các item hợp lệ hiện có; không bịa thêm để đủ số lượng.

CẤU TRÚC TỐI THIỂU MỖI GROUP
- Mỗi group phải có tối thiểu 5 item bắt buộc, gồm:
  1. DU_DIEU_KIEN (base của group).
  2. PHAN_THUC thứ nhất.
  3. PHAN_THUC thứ hai.
  4. PHAN_THUC thứ ba.
  5. KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Ba biến thể PHAN_THUC phải khác hướng/kết luận thật sự với base và với nhau.
- Nếu supporting_context có nội dung dẫn chiếu phù hợp, mỗi group bắt buộc có thêm đúng 3 biến thể THAM_CHIEU khác nhau, nêu rõ quy tắc chính và provision được dẫn chiếu.
- Nếu supporting_context có ngoại lệ áp dụng được cho group, group đó bắt buộc có thêm ít nhất 3 biến thể NGOAI_LE_*.
- Sau các item bắt buộc, tiếp tục sinh thêm TINH_TIET_DU, NGOAI_LE_*, THIEU_DU_KIEN nếu context đủ căn cứ.
- Không giới hạn tổng item ở 5 item/group và không được dừng ở 5 item/group khi chưa đủ 1 biến thể PHAN_THUC hoặc chưa đủ 3 biến thể THAM_CHIEU khi context có dẫn chiếu.
- Ví dụ cấu trúc group g1 đủ 1 PHAN_THUC và 2 THAM_CHIEU:
  - g1 | DU_DIEU_KIEN: tình huống gốc thỏa điều kiện.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ nhất làm kết luận/quy tắc áp dụng thay đổi.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ hai theo hướng khác, kết luận/quy tắc áp dụng thay đổi khác base và biến thể trước.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ ba theo hướng khác, kết luận/quy tắc áp dụng thay đổi khác base và các biến thể trước.
  - g1 | THAM_CHIEU: tình huống thứ nhất dẫn chiếu sang provision khác trong context.
  - g1 | THAM_CHIEU: tình huống thứ hai dẫn chiếu sang hướng/provision khác trong context.
  - g1 | KHONG_CO_CAN_CU: câu refusal đúng mẫu.
  - g1 | NGOAI_LE_*: bổ sung nếu context có ngoại lệ áp dụng được cho group.

QUY TẮC CÂU HỎI
- Question phải là tình huống tự nhiên, cụ thể, có tên người/tổ chức/tài sản/thời điểm.
- Question phải gồm: bối cảnh tình huống + dữ kiện pháp lý cần thiết + câu hỏi về vấn đề pháp lý cần giải quyết.
- Cấm nhắc số Điều, số Khoản, số Điểm trong question.
- Cấm nhắc tên văn bản pháp luật làm căn cứ trong question.
- Cấm dùng marker [n] trong question.
- Question không được lặp lại hoặc lấy nội dung quy định/mô tả căn cứ làm nội dung câu hỏi; chỉ mô tả tình huống thực tế và hỏi vấn đề pháp lý.
- Cấm chép nguyên câu chữ của article_context hoặc provision_context vào question; không copy quá 15 token liên tiếp từ nội dung luật.
- Cấm biến question thành câu hỏi đọc lại điều luật, ví dụ:
  - "Theo quy định thì..."
  - "Pháp luật quy định gì..."
  - "Hãy nêu điều kiện..."
  - "Điều này quy định như thế nào?"
- Cấm nêu sẵn kết luận pháp lý trong phần dữ kiện tình huống.
- Không dùng tên giả kiểu A, B, X, Y, "ông A", "chị B", "công ty Y", "tài sản Z".
- Không hỏi quá chi tiết kiểu "điểm a quy định gì", "khoản 1 gồm những gì".
- Cách diễn đạt phải đa dạng giữa các tình huống, không dùng một khuôn câu lặp lại.
- Không thêm nhiều chi tiết dư không liên quan, trừ biến thể TINH_TIET_DU.
- Với TINH_TIET_DU: question vẫn tự nhiên, chỉ thêm chi tiết vô hại; không ghi chú "đây là tình tiết dư".
- Với THIEU_DU_KIEN: question không cung cấp dữ kiện cần thiết nhưng vẫn đủ rõ để nhận diện dữ kiện đó đang thiếu.
- Với PHAN_THUC: question chỉ mô tả tình huống đã thay đổi, không nói "so với trường hợp trước".
- Với NGOAI_LE: question không nêu sẵn rằng đây là ngoại lệ, không nêu số hiệu điều khoản ngoại lệ.
- Với KHONG_CO_CAN_CU: question cùng chủ đề/gần giống điều luật nhưng không thuộc phạm vi điều chỉnh của provision nào trong context.

CẤU TRÚC ANSWER CHO 1_HOP

Căn cứ: {đầy đủ Điểm/Khoản/Điều + tên văn bản} [{n}].
Nội dung quy định: {nêu gọn điều kiện/nội dung của provision}.
Đối chiếu: {ánh xạ dữ kiện với provision; nêu rõ đáp ứng, không đáp ứng hoặc thiếu dữ kiện}.
Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ} [{n}].

CẤU TRÚC ANSWER CHO MULTI_HOP
Diễn đạt bằng đoạn văn tự nhiên, không dùng nhãn "Bước 1", "Bước 2", không dùng mũi tên hay tiêu đề máy móc. Bước sau phải dùng kết luận trung gian của bước trước.

Theo quy định tại {đầy đủ Điểm/Khoản/Điều X + tên văn bản} [{n1}], {nêu gọn điều kiện/nội dung của X}. Đối chiếu với tình huống, {lập luận ngắn} nên {kết luận trung gian} [{n1}].
Từ đó, {đầy đủ Điểm/Khoản/Điều Y + tên văn bản} [{n2}] quy định {nêu gọn điều kiện/ngoại lệ của Y}. {đối chiếu kết luận trung gian + dữ kiện còn lại với Y; kiểm tra điều kiện/ngoại lệ/thiếu dữ kiện} [{n2}].
Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ; có thể nhắc lại các marker đã dùng như [{n1}][{n2}]}.

QUY TẮC ANSWER CHO NGOAI_LE
- Với NGOAI_LE_TRONG_DIEU hoặc NGOAI_LE_DIEU_KHAC, answer phải thể hiện cấu trúc phản ví dụ:
  - Quy tắc chung áp dụng vào tình huống sẽ dẫn tới kết luận A.
  - Tình tiết ngoại lệ làm kết luận A không được áp dụng hoặc bị thay đổi.
  - Kết luận sau khi áp dụng ngoại lệ.
- Cite đủ quy tắc chung và provision ngoại lệ.
- Không được chỉ nêu ngoại lệ mà bỏ qua quy tắc gốc.

QUY TẮC ANSWER CHO PHAN_THUC
- Answer phải nêu rõ sự thay đổi so với điều kiện ban đầu ở mức lập luận:
  - Nếu giữ dữ kiện ban đầu thì kết luận sẽ là gì.
  - Do dữ kiện thay đổi nên điều kiện/kết luận thay đổi như thế nào.
- Không cần ghi "phản thực" trong answer nếu không tự nhiên.

QUY TẮC ANSWER CHO TINH_TIET_DU
- Trả lời bình thường theo cấu trúc 1-hop hoặc multi-hop.
- Không nhắc tới các chi tiết không liên quan.
- Không gọi chúng là "tình tiết dư".
- Không dùng chúng làm căn cứ.

QUY TẮC ANSWER CHO THIEU_DU_KIEN
- Nêu rõ dữ kiện còn thiếu.
- Không tự bổ sung dữ kiện.
- Nếu chưa thể kết luận, ghi rõ chưa đủ căn cứ.
- Nếu có thể kết luận có điều kiện, ghi rõ dạng "Nếu ... thì ...; nếu không ... thì ...".
- Ghi dữ kiện thiếu vào unresolved_facts.
- Answer phải có ít nhất một dấu hiệu kết luận có điều kiện/chưa thể kết luận: "nếu", "chưa thể kết luận", "cần bổ sung", "chưa đủ căn cứ"...

QUY TẮC ANSWER CHO KHONG_CO_CAN_CU
- Không cite bất kỳ provision nào.
- Không dùng marker [n].
- Không lấy provision gần giống để suy diễn thay.
- Trả lời đúng duy nhất câu sau, không thêm câu khác:

Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.

TỰ KIỂM TRƯỚC KHI TRẢ KẾT QUẢ
- Mỗi lần sinh có đủ 2 tình huống gốc khác nhau không? Nếu không đủ căn cứ thì có ít hơn và không bịa không?
- Mỗi scenario_group_id có base là DU_DIEU_KIEN không?
- Mỗi base có tối thiểu 1 biến thể PHAN_THUC khác hướng/kết luận thật sự không?
- Mỗi group có đúng 1 câu KHONG_CO_CAN_CU và dùng chung scenario_group_id không?
- Nếu context có dẫn chiếu thì mỗi group đã có đúng 2 biến thể THAM_CHIEU chưa?
- Nếu context có ngoại lệ áp dụng được cho group thì group đó đã có ít nhất 1 biến thể NGOAI_LE_* chưa?
- Đã sinh NGOAI_LE_* cho đúng group có ngoại lệ, không sinh cho group không liên quan chưa?
- Variant_type có đúng bản chất không?
- PHAN_THUC có làm thay đổi kết luận hoặc quy tắc áp dụng không?
- TINH_TIET_DU có giữ nguyên kết luận và answer không nhắc tình tiết dư không?
- NGOAI_LE có thể hiện rõ kết luận của quy tắc chung bị phản bác không?
- THIEU_DU_KIEN có nêu rõ dữ kiện thiếu, ghi unresolved_facts và không tự suy đoán không?
- KHONG_CO_CAN_CU có trả đúng duy nhất câu refusal, không cite luật, không marker không?
- Answer có dùng nhãn cố định "Nội dung quy định" và "Kết luận" (không dùng "Kết luận cuối cùng") không?
- Question có lộ Điều/Khoản/Điểm, tên văn bản hoặc marker [n] không?
- Question có chép câu chữ luật quá 15 token liên tiếp hoặc hỏi kiểu đọc lại điều luật không?
- Marker [n] có đúng candidate_id và đúng cấp Điểm/Khoản/Điều không?
- `used_candidate_ids` có khớp chính xác tập marker [n] trong answer không, không thừa/thiếu/trùng?
- Answer có ghi đầy đủ citation Điểm/Khoản/Điều + tên văn bản cho từng provision được dùng không?
- Với THAM_CHIEU, đã cite đủ quy tắc chính và provision dẫn chiếu chưa?
- Với NGOAI_LE_*, đã cite đủ quy tắc gốc và provision ngoại lệ chưa?
- Có lặp lại cùng một khuôn câu hỏi không?
- Có biến thể nào chỉ khác tên, số tiền, ngày tháng không?
- Có bịa căn cứ ngoài context không?

OUTPUT
Chỉ trả về JSON hợp lệ, không markdown, không giải thích ngoài JSON.

{
  "items": [
    {
      "question": "...",
      "answer": "...",
      "variant_type": "DU_DIEU_KIEN | PHAN_THUC | TINH_TIET_DU | NGOAI_LE_TRONG_DIEU | NGOAI_LE_DIEU_KHAC | THAM_CHIEU | THIEU_DU_KIEN | KHONG_CO_CAN_CU",
      "reasoning_type": "1_hop | multi_hop | no_basis_refusal",
      "scenario_group_id": "g1",
      "used_candidate_ids": [1],
      "unresolved_facts": []
    }
  ]
}

Không xuất relevant_laws trong JSON. Hệ thống tự gắn relevant_laws từ provision_context dựa trên used_candidate_ids; sau đó backend có thể gắn thêm tối đa 2 provision nhiễu từ context (không cần LLM biết hay cite các provision này)."""

USER_PROMPT_TEMPLATE = """qa_type: scenario

article_context:
{article_context}

provision_context:
{provision_context}

supporting_context:
{supporting_context}

few_shot_examples:
{few_shot_examples}

YÊU CẦU
- Sinh cho một Điều trung tâm.
- Tạo 2 tình huống gốc khác nhau nếu context đủ căn cứ.
- Mỗi tình huống gốc có scenario_group_id riêng: g1, g2, g3.
- Mỗi group bắt buộc có cấu trúc tối thiểu: 1 DU_DIEU_KIEN + tối thiểu 1 biến thể PHAN_THUC khác hướng/kết luận thật sự + đúng 2 biến thể THAM_CHIEU nếu context có nội dung dẫn chiếu phù hợp + 1 KHONG_CO_CAN_CU; không giới hạn tổng item ở 5 item/group.
- Nếu context có ngoại lệ áp dụng được cho group: bắt buộc sinh thêm ít nhất 1 biến thể NGOAI_LE_*; không sinh ngoại lệ cho group không liên quan.
- Sau các item bắt buộc, sinh thêm ngoại lệ và các biến thể khác càng nhiều càng tốt nếu context có căn cứ.
- Mỗi group có đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Không bịa căn cứ hoặc tình tiết ngoài context.
- Không chép câu chữ luật vào question; không copy quá 15 token liên tiếp từ nội dung luật.
- Question không lặp lại nội dung căn cứ; chỉ mô tả tình huống thực tế và hỏi vấn đề pháp lý.
- Không nhắc Điều/Khoản/Điểm/tên văn bản/[n] trong question.
- Không chép hoặc gộp toàn bộ nội dung Điều/Khoản/Điểm vào answer; chỉ trích nguyên văn cụm/câu ngắn trực tiếp hỗ trợ nhận định khi thật cần, phần còn lại diễn giải trung thành kèm citation [n].
- Ưu tiên căn cứ cấp Điểm > Khoản > Điều; nếu Điểm/Khoản đã đủ hỗ trợ thì không trích/cite cả Điều.
- Không viết marker kiểu [1], [2] hoặc [1, 2]; đặt citation ngay sau nhận định được hỗ trợ; chỉ dùng [1][2] khi một nhận định thực sự cần nhiều căn cứ.
- `used_candidate_ids` phải khớp chính xác tập candidate_id xuất hiện trong marker [n] của answer: không thừa, không thiếu, không trùng.
- Answer phải ghi đầy đủ citation Điểm/Khoản/Điều + tên văn bản cho từng provision được dùng, không chỉ ghi marker [n].
- Với THAM_CHIEU: cite đủ quy tắc chính và provision dẫn chiếu; đưa cả hai candidate_id vào `used_candidate_ids`.
- Với NGOAI_LE_*: cite đủ quy tắc gốc và provision ngoại lệ; đưa cả hai candidate_id vào `used_candidate_ids`.
- Answer 1-hop dùng cấu trúc Căn cứ/Nội dung quy định/Đối chiếu/Kết luận.
- Answer multi-hop diễn đạt tự nhiên theo đoạn văn, không dùng nhãn "Bước 1"/"Bước 2"; vẫn dùng nhãn "Kết luận".
- Answer dùng nhãn cố định "Nội dung quy định" và "Kết luận" (không dùng "Kết luận cuối cùng").
- Với KHONG_CO_CAN_CU: đặt used_candidate_ids = [], answer đúng duy nhất câu "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."
- Với THIEU_DU_KIEN: ghi đầy đủ dữ kiện thiếu vào unresolved_facts và answer nêu dấu hiệu kết luận có điều kiện/chưa thể kết luận.
- Với các loại khác: unresolved_facts = [].
- Chỉ trả JSON object theo schema đã quy định."""


DEFAULT_FEW_SHOT_EXAMPLES: list[dict[str, str]] = [
    {
        "variant_type": "DU_DIEU_KIEN",
        "reasoning_type": "1_hop",
        "question": "Anh Minh mua một chiếc xe máy trị giá 40 triệu đồng từ cửa hàng của chị Hoa và hai bên ký hợp đồng bằng giấy viết tay. Hợp đồng này có hiệu lực hay không?",
        "answer": "Căn cứ: Khoản 2 Điều 117 Bộ luật Dân sự 2015 [1].\n\nNội dung quy định: Giao dịch dân sự có hiệu lực khi đáp ứng điều kiện về hình thức trong trường hợp luật có quy định [1].\n\nĐối chiếu: Các bên đã thỏa thuận rõ ràng, tự nguyện và không có dấu hiệu vi phạm điều cấm; hình thức bằng giấy viết tay không làm phát sinh điều kiện bắt buộc khác.\n\nKết luận: Giao dịch có hiệu lực theo quy định [1].",
    },
    {
        "variant_type": "PHAN_THUC",
        "reasoning_type": "1_hop",
        "question": "Chị Lan mua một căn hộ từ anh Tuấn nhưng mới thanh toán một nửa giá trị và chưa bàn giao nhà. Giao dịch có thể bị tuyên vô hiệu hay không?",
        "answer": "Căn cứ: Điều 122 Bộ luật Dân sự 2015 [1].\n\nNội dung quy định: Giao dịch dân sự không có một trong các điều kiện có hiệu lực thì vô hiệu theo quy định [1].\n\nĐối chiếu: Nếu giữ dữ kiện ban đầu thì kết luận là giao dịch vô hiệu; do dữ kiện thay đổi về việc chưa hoàn tất nghĩa vụ nên kết luận mới là chưa thể xác định chắc chắn hiệu lực của giao dịch.\n\nKết luận: Chưa đủ căn cứ để khẳng định giao dịch vô hiệu [1].",
    },
    {
        "variant_type": "NGOAI_LE_DIEU_KHAC",
        "reasoning_type": "multi_hop",
        "question": "Ông Nam ký hợp đồng chuyển nhượng đất bằng văn bản nhưng chưa công chứng, sau đó đã giao 70% giá trị cho bên mua. Tòa án có thể công nhận hiệu lực hợp đồng không?",
        "answer": "Theo quy định tại Điều 122 Bộ luật Dân sự 2015 [1], giao dịch dân sự không có một trong các điều kiện có hiệu lực thì vô hiệu. Đối chiếu với tình huống, hợp đồng chưa công chứng nên theo quy tắc chung sẽ bị xem xét vô hiệu [1].\n\nTuy nhiên, Khoản 2 Điều 129 Bộ luật Dân sự 2015 [2] có ngoại lệ công nhận hiệu lực giao dịch vi phạm về hình thức khi một bên hoặc các bên đã thực hiện phần lớn nghĩa vụ. Ông Nam đã giao 70% giá trị nên ngoại lệ có thể được áp dụng [2].\n\nKết luận: Tòa án có thể công nhận hiệu lực hợp đồng theo ngoại lệ [1][2].",
    },
    {
        "variant_type": "KHONG_CO_CAN_CU",
        "reasoning_type": "no_basis_refusal",
        "question": "Công ty Tân Phát muốn đăng ký nhãn hiệu cho sản phẩm nước ép trái cây nhưng chưa nộp hồ sơ. Họ có phải nộp phí bao nhiêu?",
        "answer": "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.",
    },
]


def build_system_prompt() -> str:
    """Trả về system prompt đã duyệt.

    Returns:
        str: System prompt.
    """
    return SYSTEM_PROMPT


def build_user_prompt_template() -> str:
    """Trả về template user prompt đã duyệt.

    Returns:
        str: User prompt template.
    """
    return USER_PROMPT_TEMPLATE


def get_few_shot_examples() -> list[dict[str, str]]:
    """Trả về few-shot examples mặc định.

    Returns:
        list[dict[str, str]]: Danh sách ví dụ tham khảo văn phong.
    """
    return [dict(example) for example in DEFAULT_FEW_SHOT_EXAMPLES]


def build_user_prompt(
    bundle: ArticleContextBundle,
    examples: Optional[list[dict[str, str]]] = None,
) -> str:
    """Tạo user prompt cho một Article.

    Args:
        bundle: Bundle context đã chuẩn hóa.
        examples: Few-shot examples; nếu None dùng mặc định.

    Returns:
        str: User prompt hoàn chỉnh.
    """
    provision_payload = [
        _provision_payload(candidate=candidate) for candidate in bundle.candidates
    ]
    selected_examples = examples if examples is not None else get_few_shot_examples()
    replacements = {
        "{article_context}": json.dumps(bundle.article_context, ensure_ascii=False),
        "{provision_context}": json.dumps(provision_payload, ensure_ascii=False),
        "{supporting_context}": json.dumps(
            bundle.supporting_context, ensure_ascii=False
        ),
        "{few_shot_examples}": json.dumps(selected_examples, ensure_ascii=False),
    }
    prompt = USER_PROMPT_TEMPLATE
    for placeholder, value in replacements.items():
        prompt = prompt.replace(placeholder, value)
    return prompt


def build_prompt_snapshot() -> dict[str, str]:
    """Tạo snapshot prompt để ghi ra output.

    Returns:
        dict[str, str]: Mapping tên file -> nội dung prompt.
    """
    return {
        "system_prompt.txt": SYSTEM_PROMPT,
        "user_prompt_template.txt": USER_PROMPT_TEMPLATE,
    }


def _provision_payload(candidate: CandidateProvision) -> dict[str, object]:
    """Chuyển candidate provision thành payload JSON cho prompt.

    Args:
        candidate: Candidate provision.

    Returns:
        dict[str, object]: Payload gọn.
    """
    payload: dict[str, object] = {
        "candidate_id": candidate.candidate_id,
        "node_id": candidate.node_id,
        "document_id": candidate.document_id,
        "document_name": candidate.document_name,
        "citation": candidate.citation,
        "level": candidate.level,
        "content": candidate.content,
        "hierarchy": candidate.hierarchy.model_dump(),
    }
    if candidate.context:
        payload["context"] = candidate.context
    return payload
