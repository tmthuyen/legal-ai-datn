"""
python scripts/gradio_api.py
"""

import json
import time

from gradio_client import Client

legal_api_prefix = "/generate"


class LegalGradioProviderService:
    def __init__(self, endpoint_url: str):
        self._client = Client(endpoint_url)

    def extract_facts(
        self, task_id: str, messages: list[dict], extras: dict = None
    ) -> dict:
        """Gọi API Gradio để trích xuất dữ kiện pháp lý từ câu hỏi và bối cảnh pháp luật.

        Args:
            task_id (str): ID của task cần thực hiện.
            messages (list[dict]): Danh sách các message cần gửi đến API.
            extras (dict | None): Các tham số bổ sung cho cuộc gọi API: params (temperature, max_new_tokens, ...), output_format.
        """

        print(
            f"Calling Legal API with task_id: {task_id}, messages: {json.dumps(messages, ensure_ascii=False)}, extras: {extras}"
        )

        payload = {
            "task_id": task_id,
            "messages": messages,
            "extras": extras or {},
        }

        response = self._client.predict(
            payload=json.dumps(payload, ensure_ascii=False),
            api_name="extract_facts",
        )

        return {
            "output": response["result"]["output"],
            "response": response,
        }

    def generate(
        self,
        task_id: str,
        messages: list[dict],
        api_name: str,
        extras: dict = {
            "params": {
                "temperature": 0.2,
                "max_new_tokens": 512,
                "top_p": 0.9,
                "repetition_penalty": 1.0,
            },
            "output_format": "text",
        },
    ) -> dict:
        """Sinh response từ mô hình pháp lý dựa trên task_id và messages trên gradio

        Args:
            task_id (str): ID của task cần thực hiện.
            messages (list[dict]): Danh sách các message cần gửi đến API.
            api_name (str): Tên API cần gọi.
            extras (dict | None): Các tham số bổ sung cho cuộc gọi API: params (temperature, max_new_tokens, ...), output_format.
        """

        print(
            f"Calling Legal API with task_id: {task_id}, messages: {json.dumps(messages, ensure_ascii=False)}, api_name: {api_name}, extras: {extras}"
        )

        payload = {
            "task_id": task_id,
            "messages": messages,
            "extras": extras or {},
        }

        response = self._client.predict(
            payload=json.dumps(payload, ensure_ascii=False),
            api_name=api_name,
        )

        return {
            "output": response["result"]["output"],
            "response": response,
        }


test_messages = [
    [
        {
            "role": "system",
            "content": "Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi\nchính xác, có căn cứ pháp luật và lập luận rõ ràng.\n\n- Trả lời và diễn đạt tự nhiên bằng tiếng Việt\n- Chỉ sử dụng thông tin và căn cứ được cung cấp.\n- Không tự bổ sung tình tiết hoặc căn cứ pháp luật.\n- Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.\n- Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.\n- Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.\n- Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.",
        },
        {
            "role": "user",
            "content": "TASK: LEGAL_QUESTION_ANSWERING\n\nNHIỆM VỤ:\nTrả lời QUESTION dựa trên LEGAL_CONTEXT.\n\nDỮ LIỆU ĐẦU VÀO:\n- QUESTION: Câu hỏi hoặc tình huống pháp lý cần giải đáp.\n- LEGAL_CONTEXT: Tập hợp các quy định pháp luật được cung cấp.\n- citation_id: Mã trích dẫn của từng căn cứ trong LEGAL_CONTEXT.\n\nLỰA CHỌN CĂN CỨ PHÁP LUẬT:\n- Xác định vấn đề pháp lý cần giải đáp trong QUESTION.\n- Lựa chọn các quy định cần thiết từ LEGAL_CONTEXT.\n- Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu,\nsửa đổi, bổ sung và quan hệ giữa các quy định có liên quan.\n- Không sử dụng quy định ngoài LEGAL_CONTEXT.\n- Không sử dụng quy định không liên quan đến QUESTION.\n\nYÊU CẦU LẬP LUẬN:\nĐối với QUESTION hỏi về quy định pháp luật:\n- Tổng hợp các quy định liên quan để trả lời trực tiếp.\n\nĐối với QUESTION mô tả tình huống pháp lý:\n1. Trình bày các quy định và điều kiện áp dụng liên quan.\n2. Đối chiếu tình tiết trong QUESTION với các điều kiện\nvà ngoại lệ của từng quy định.\n3. Xác định hệ quả pháp lý từ kết quả đối chiếu.\n4. Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều\nquy định để giải đáp QUESTION.\n\n- Không tự bổ sung tình tiết ngoài QUESTION.\n- Không coi điều kiện pháp luật là tình tiết thực tế.\n- Nếu thiếu tình tiết, trả lời có điều kiện và nêu rõ\nnhững vấn đề chưa thể xác định.\n- Nếu LEGAL_CONTEXT không đủ căn cứ, nêu rõ giới hạn\ncủa kết luận.\n\nYÊU CẦU TRÍCH DẪN:\n- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.\n- Sử dụng citation_id tương ứng trong LEGAL_CONTEXT.\n- Đặt mã trích dẫn ngay sau nhận định được hỗ trợ.\n- Sử dụng định dạng [1], [2] hoặc [1][2].\n- Không sử dụng định dạng [1, 2].\n- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định\nphụ thuộc vào nhiều quy định.\n- Không tự tạo citation_id.\n- Trong các citation có nội dung trực tiếp hỗ trợ nhận định,\nBẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.\n- Nếu LEGAL_CONTEXT có citation cấp Điểm trực tiếp\nhỗ trợ nhận định, phải sử dụng citation cấp Điểm.\nKhông được thay thế bằng citation cấp Điều tổng quát.\n- Mỗi điều kiện pháp lý phải được gắn citation riêng\ntương ứng với quy định trực tiếp xác lập điều kiện đó.\n- Khi tổng hợp nhiều điều kiện thuộc nhiều Điểm,\nphải trích dẫn đầy đủ từng citation tương ứng.\n- Chỉ dùng citation cấp Điều khi không có citation\ncấp Khoản hoặc Điểm phù hợp.\n\nYÊU CẦU TRÌNH BÀY:\n- Trình bày câu trả lời bằng tiếng Việt tự nhiên,\nrõ ràng, đúng trọng tâm.\n- Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT\nnhưng không làm thay đổi ý nghĩa pháp lý.\n- Chỉ trích nguyên văn quy định khi cần thiết.\n- Không trích toàn bộ điều luật rồi lặp lại nội dung\ncủa các khoản, điểm thuộc điều luật đó.\n- Không lặp lại quy định, lập luận hoặc kết luận.\n- Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ\ncó ảnh hưởng đến kết luận.\n- Không thuật lại các bước xử lý hoặc liệt kê\ntoàn bộ nội dung LEGAL_CONTEXT.\n\nDưới đây là QUESTION và LEGAL_CONTEXT:\nQUESTION:\nTôi mua căn hộ chung cư nhưng chủ đầu tư chậm bàn giao 2 năm. Tôi được bồi thường những gì?\n\nLEGAL_CONTEXT:\n[1] Khoản 1 Điều 2 của Nghị quyết 02/2022/NQ-HĐTP hướng dẫn áp dụng một số quy định của Bộ luật Dân sự về trách nhiệm bồi thường thiệt hại ngoài hợp đồng\nNội dung: Về căn cứ phát sinh trách nhiệm bồi thường thiệt hại quy định tại Điều 584 của Bộ luật Dân sự\nKhoản 1. Trách nhiệm bồi thường thiệt hại đối với trường hợp quy định tại khoản 1 Điều 584 của Bộ luật Dân sự phát sinh khi có đầy đủ các yếu tố sau đây:\nĐiểm a) Có hành vi xâm phạm tính mạng, sức khỏe, danh dự, nhân phẩm, uy tín, tài sản, quyền, lợi ích hợp pháp khác của người khác;\nĐiểm b) Có thiệt hại xảy ra là thiệt hại về vật chất, thiệt hại về tinh thần; Thiệt hại về vật chất là tổn thất vật chất thực tế xác định được của chủ thể bị xâm phạm, bao gồm tổn thất về tài sản mà không khắc phục được; chi phí hợp lý để ngăn chặn, hạn chế, khắc phục thiệt hại; thu nhập thực tế bị mất hoặc bị giảm sút do tài sản, sức khỏe, tính mạng, danh dự, nhân phẩm, uy tín, quyền và lợi ích hợp pháp khác bị xâm phạm. Thiệt hại về tinh thần là tổn thất tinh thần do bị xâm phạm tính mạng, sức khỏe, danh dự, nhân phẩm, uy tín, quyền và lợi ích nhân thân khác mà chủ thể bị xâm phạm hoặc người thân thích của họ phải chịu và cần phải được bồi thường một khoản tiền bù đắp tổn thất đó.\nĐiểm c) Có mối quan hệ nhân quả giữa thiệt hại xảy ra và hành vi xâm phạm. Thiệt hại xảy ra phải là kết quả tất yếu của hành vi xâm phạm và ngược lại hành vi xâm phạm là nguyên nhân gây ra thiệt hại.\n\n[2] Khoản 2 Điều 2 của Nghị quyết 02/2022/NQ-HĐTP hướng dẫn áp dụng một số quy định của Bộ luật Dân sự về trách nhiệm bồi thường thiệt hại ngoài hợp đồng\nNội dung: Về căn cứ phát sinh trách nhiệm bồi thường thiệt hại quy định tại Điều 584 của Bộ luật Dân sự\nKhoản 2. Tài sản gây thiệt hại thì chủ sở hữu, người chiếm hữu tài sản phải chịu trách nhiệm bồi thường thiệt hại, trừ trường hợp hướng dẫn tại khoản 3 Điều này.\nĐiểm a) Chủ sở hữu tài sản phải bồi thường thiệt hại do tài sản gây ra, trừ trường hợp người chiếm hữu tài sản đó phải chịu trách nhiệm bồi thường theo hướng dẫn tại điểm b khoản 2 Điều này. Chủ sở hữu tài sản được xác định tại thời điểm tài sản gây thiệt hại theo quy định của pháp luật. Trường hợp tài sản đang được giao dịch thì phải xác định thời điểm chuyển giao quyền sở hữu để xác định chủ sở hữu tài sản gây thiệt hại. Ví dụ: A bán nhà cho B, hợp đồng mua bán nhà đã được công chứng, B đã giao 80% tiền mua nhà cho A nhưng chưa nhận nhà thì nhà bị cháy, lan sang cháy nhà C gây thiệt hại. Theo quy định tại khoản 1 Điều 12 của Luật Nhà ở năm 2014 thì thời điểm chuyển giao quyền sở hữu là thời điểm bên mua đã thanh toán đủ tiền và nhận nhà, trừ trường hợp có thỏa thuận khác. Trường hợp này, B chưa thanh toán đủ tiền và chưa nhận bàn giao nhà nên A chưa chuyển giao quyền sở hữu nhà cho B. Vì vậy, A vẫn là chủ sở hữu hợp pháp đối với ngôi nhà và phải chịu trách nhiệm bồi thường thiệt hại cho C.\nĐiểm b) Người chiếm hữu mà không phải là chủ sở hữu phải bồi thường thiệt hại nếu đang nắm giữ, chi phối trực tiếp hoặc gián tiếp tài sản như chủ thể có quyền đối với tài sản tại thời điểm gây thiệt hại. Ví dụ: A là chủ sở hữu xe ô tô đã giao xe ô tô đó cho B. B lái xe ô tô tham gia giao thông đã gây tai nạn và gây thiệt hại thì cần phân biệt: - Nếu A thuê B lái xe ô tô và trả tiền công cho B, việc sử dụng xe ô tô là do A quyết định. Trong trường hợp này, A là người chiếm hữu, chi phối đối với xe ô tô. Do đó, A phải chịu trách nhiệm bồi thường thiệt hại, trừ trường hợp có thỏa thuận khác. - Nếu A giao xe ô tô cho B thông qua hợp đồng cho thuê tài sản hợp pháp, việc sử dụng xe ô tô là do B quyết định. Trong trường hợp này, B là người chiếm hữu, chi phối đối với xe ô tô. Do đó, B phải bồi thường thiệt hại, trừ trường hợp có thỏa thuận khác.\n\n[3] Điều 584 Mục 1 Chương XX Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Căn cứ phát sinh trách nhiệm bồi thường thiệt hại\nKhoản 1. Người nào có hành vi xâm phạm tính mạng, sức khỏe, danh dự, nhân phẩm, uy tín, tài sản, quyền, lợi ích hợp pháp khác của người khác mà gây thiệt hại thì phải bồi thường, trừ trường hợp Bộ luật này, luật khác có liên quan quy định khác.\nKhoản 2. Người gây thiệt hại không phải chịu trách nhiệm bồi thường thiệt hại trong trường hợp thiệt hại phát sinh là do sự kiện bất khả kháng hoặc hoàn toàn do lỗi của bên bị thiệt hại, trừ trường hợp có thỏa thuận khác hoặc luật có quy định khác.\nKhoản 3. Trường hợp tài sản gây thiệt hại thì chủ sở hữu, người chiếm hữu tài sản phải chịu trách nhiệm bồi thường thiệt hại, trừ trường hợp thiệt hại phát sinh theo quy định tại khoản 2 Điều này.\n\n[4] Khoản 1 Điều 584 Mục 1 Chương XX Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Người nào có hành vi xâm phạm tính mạng, sức khỏe, danh dự, nhân phẩm, uy tín, tài sản, quyền, lợi ích hợp pháp khác của người khác mà gây thiệt hại thì phải bồi thường, trừ trường hợp Bộ luật này, luật khác có liên quan quy định khác.",
        },
    ],
    [
        {
            "role": "system",
            "content": "Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi\nchính xác, có căn cứ pháp luật và lập luận rõ ràng.\n\n- Trả lời và diễn đạt tự nhiên bằng tiếng Việt\n- Chỉ sử dụng thông tin và căn cứ được cung cấp.\n- Không tự bổ sung tình tiết hoặc căn cứ pháp luật.\n- Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.\n- Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.\n- Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.\n- Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.",
        },
        {
            "role": "user",
            "content": "TASK: LEGAL_QUESTION_ANSWERING\n\nNHIỆM VỤ:\nTrả lời QUESTION dựa trên LEGAL_CONTEXT.\n\nDỮ LIỆU ĐẦU VÀO:\n- QUESTION: Câu hỏi hoặc tình huống pháp lý cần giải đáp.\n- LEGAL_CONTEXT: Tập hợp các quy định pháp luật được cung cấp.\n- citation_id: Mã trích dẫn của từng căn cứ trong LEGAL_CONTEXT.\n\nLỰA CHỌN CĂN CỨ PHÁP LUẬT:\n- Xác định vấn đề pháp lý cần giải đáp trong QUESTION.\n- Lựa chọn các quy định cần thiết từ LEGAL_CONTEXT.\n- Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu,\nsửa đổi, bổ sung và quan hệ giữa các quy định có liên quan.\n- Không sử dụng quy định ngoài LEGAL_CONTEXT.\n- Không sử dụng quy định không liên quan đến QUESTION.\n\nYÊU CẦU LẬP LUẬN:\nĐối với QUESTION hỏi về quy định pháp luật:\n- Tổng hợp các quy định liên quan để trả lời trực tiếp.\n\nĐối với QUESTION mô tả tình huống pháp lý:\n1. Trình bày các quy định và điều kiện áp dụng liên quan.\n2. Đối chiếu tình tiết trong QUESTION với các điều kiện\nvà ngoại lệ của từng quy định.\n3. Xác định hệ quả pháp lý từ kết quả đối chiếu.\n4. Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều\nquy định để giải đáp QUESTION.\n\n- Không tự bổ sung tình tiết ngoài QUESTION.\n- Không coi điều kiện pháp luật là tình tiết thực tế.\n- Nếu thiếu tình tiết, trả lời có điều kiện và nêu rõ\nnhững vấn đề chưa thể xác định.\n- Nếu LEGAL_CONTEXT không đủ căn cứ, nêu rõ giới hạn\ncủa kết luận.\n\nYÊU CẦU TRÍCH DẪN:\n- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.\n- Sử dụng citation_id tương ứng trong LEGAL_CONTEXT.\n- Đặt mã trích dẫn ngay sau nhận định được hỗ trợ.\n- Sử dụng định dạng [1], [2] hoặc [1][2].\n- Không sử dụng định dạng [1, 2].\n- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định\nphụ thuộc vào nhiều quy định.\n- Không tự tạo citation_id.\n- Trong các citation có nội dung trực tiếp hỗ trợ nhận định,\nBẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.\n- Nếu LEGAL_CONTEXT có citation cấp Điểm trực tiếp\nhỗ trợ nhận định, phải sử dụng citation cấp Điểm.\nKhông được thay thế bằng citation cấp Điều tổng quát.\n- Mỗi điều kiện pháp lý phải được gắn citation riêng\ntương ứng với quy định trực tiếp xác lập điều kiện đó.\n- Khi tổng hợp nhiều điều kiện thuộc nhiều Điểm,\nphải trích dẫn đầy đủ từng citation tương ứng.\n- Chỉ dùng citation cấp Điều khi không có citation\ncấp Khoản hoặc Điểm phù hợp.\n\nYÊU CẦU TRÌNH BÀY:\n- Trình bày câu trả lời bằng tiếng Việt tự nhiên,\nrõ ràng, đúng trọng tâm.\n- Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT\nnhưng không làm thay đổi ý nghĩa pháp lý.\n- Chỉ trích nguyên văn quy định khi cần thiết.\n- Không trích toàn bộ điều luật rồi lặp lại nội dung\ncủa các khoản, điểm thuộc điều luật đó.\n- Không lặp lại quy định, lập luận hoặc kết luận.\n- Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ\ncó ảnh hưởng đến kết luận.\n- Không thuật lại các bước xử lý hoặc liệt kê\ntoàn bộ nội dung LEGAL_CONTEXT.\n\nDưới đây là QUESTION và LEGAL_CONTEXT:\nQUESTION:\nHai bên mua bán nhà bằng giấy viết tay, bên mua đã trả đủ tiền và nhận nhà. Hợp đồng có hiệu lực không?\n\nLEGAL_CONTEXT:\n[1] Điều 430 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Hợp đồng mua bán tài sản\nHợp đồng mua bán tài sản là sự thỏa thuận giữa các bên, theo đó bên bán chuyển quyền sở hữu tài sản cho bên mua và bên mua trả tiền cho bên bán. Hợp đồng mua bán nhà ở, mua bán nhà để sử dụng vào mục đích khác được thực hiện theo quy định của Bộ luật này, Luật nhà ở và luật khác có liên quan.\n\n[2] Điều 434 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Thời hạn thực hiện hợp đồng mua bán\nKhoản 1. Thời hạn thực hiện hợp đồng mua bán do các bên thỏa thuận. Bên bán phải giao tài sản cho bên mua đúng thời hạn đã thỏa thuận; bên bán chỉ được giao tài sản trước hoặc sau thời hạn nếu được bên mua đồng ý.\nKhoản 2. Khi các bên không thỏa thuận thời hạn giao tài sản thì bên mua có quyền yêu cầu bên bán giao tài sản và bên bán cũng có quyền yêu cầu bên mua nhận tài sản bất cứ lúc nào, nhưng phải báo trước cho nhau một thời gian hợp lý.\nKhoản 3. Bên mua thanh toán tiền mua theo thời gian thỏa thuận. Nếu không xác định hoặc xác định không rõ ràng thời gian thanh toán thì bên mua phải thanh toán ngay tại thời điểm nhận tài sản mua hoặc nhận giấy tờ chứng nhận quyền sở hữu tài sản.\n\n[3] Khoản 4 Điều 455 Mục 2 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Mỗi bên đều được coi là người bán đối với tài sản giao cho bên kia và là người mua đối với tài sản nhận về. Các quy định về hợp đồng mua bán từ Điều 430 đến Điều 439, từ Điều 441 đến Điều 449 và Điều 454 của Bộ luật này cũng được áp dụng đối với hợp đồng trao đổi tài sản.\n\n[4] Điều 436 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Phương thức giao tài sản\nKhoản 1. Tài sản được giao theo phương thức do các bên thỏa thuận; nếu không có thỏa thuận thì tài sản do bên bán giao một lần và trực tiếp cho bên mua.\nKhoản 2. Trường hợp theo thỏa thuận, bên bán giao tài sản cho bên mua thành nhiều lần mà bên bán thực hiện không đúng nghĩa vụ ở một lần nhất định thì bên mua có thể hủy bỏ phần hợp đồng liên quan đến lần vi phạm đó và yêu cầu bồi thường thiệt hại.\n\n[5] Điều 431 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Đối tượng của hợp đồng mua bán\nKhoản 1. Tài sản được quy định tại Bộ luật này đều có thể là đối tượng của hợp đồng mua bán. Trường hợp theo quy định của luật, tài sản bị cấm hoặc bị hạn chế chuyển nhượng thì tài sản là đối tượng của hợp đồng mua bán phải phù hợp với các quy định đó.\nKhoản 2. Tài sản bán thuộc sở hữu của người bán hoặc người bán có quyền bán.\n\n[6] Điều 438 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Trách nhiệm do giao vật không đồng bộ\nKhoản 1. Trường hợp vật được giao không đồng bộ làm cho mục đích sử dụng của vật không đạt được thì bên mua có một trong các quyền sau đây:\nĐiểm a) Nhận và yêu cầu bên bán giao tiếp phần hoặc bộ phận còn thiếu, yêu cầu bồi thường thiệt hại và hoãn thanh toán phần hoặc bộ phận đã nhận cho đến khi vật được giao đồng bộ;\nĐiểm b) Hủy bỏ hợp đồng và yêu cầu bồi thường thiệt hại.\nKhoản 2. Trường hợp bên mua đã trả tiền nhưng chưa nhận vật do giao không đồng bộ thì được trả lãi đối với số tiền đã trả theo lãi suất thỏa thuận giữa các bên nhưng không được vượt quá mức lãi suất được quy định tại khoản 1 Điều 468 của Bộ luật này; nếu không có thỏa thuận thì thực hiện theo quy định tại khoản 2 Điều 468 của Bộ luật này và yêu cầu bên bán bồi thường thiệt hại do giao vật không đồng bộ, kể từ thời điểm phải thực hiện hợp đồng cho đến khi vật được giao đồng bộ.\n\n[7] Điều 433 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Giá và phương thức thanh toán\nKhoản 1. Giá, phương thức thanh toán do các bên thỏa thuận hoặc do người thứ ba xác định theo yêu cầu của các bên. Trường hợp pháp luật quy định giá, phương thức thanh toán phải theo quy định của cơ quan nhà nước có thẩm quyền thì thỏa thuận của các bên phải phù hợp với quy định đó.\nKhoản 2. Trường hợp không có thỏa thuận hoặc thỏa thuận không rõ ràng về giá, phương thức thanh toán thì giá được xác định theo giá thị trường, phương thức thanh toán được xác định theo tập quán tại địa điểm và thời điểm giao kết hợp đồng.\n\n[8] Điều 437 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Trách nhiệm do giao tài sản không đúng số lượng\nKhoản 1. Trường hợp bên bán giao tài sản với số lượng nhiều hơn số lượng đã thỏa thuận thì bên mua có quyền nhận hoặc không nhận phần dôi ra; nếu nhận thì phải thanh toán đối với phần dôi ra theo giá được thỏa thuận trong hợp đồng, trừ trường hợp có thỏa thuận khác.\nKhoản 2. Trường hợp bên bán giao ít hơn số lượng đã thỏa thuận thì bên mua có một trong các quyền sau đây:\nĐiểm a) Nhận phần đã giao và định thời hạn để bên bán giao tiếp phần còn thiếu;\nĐiểm b) Nhận phần đã giao và yêu cầu bồi thường thiệt hại;\nĐiểm c) Hủy bỏ hợp đồng và yêu cầu bồi thường thiệt hại nếu việc vi phạm làm cho bên mua không đạt được mục đích giao kết hợp đồng.\n\n[9] Điều 435 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Địa điểm giao tài sản do các bên thỏa thuận; nếu không có thỏa thuận thì áp dụng quy định tại khoản 2 Điều 277 của Bộ luật này.\n\n[10] Điều 439 Mục 1 Chương XVI Phần thứ ba của Bộ luật Dân sự 2015\nNội dung: Trường hợp tài sản được giao không đúng chủng loại thì bên mua có một trong các quyền sau đây:",
        },
    ],
    [
        {
            "role": "system",
            "content": "Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi\nchính xác, có căn cứ pháp luật và lập luận rõ ràng.\n\n- Trả lời và diễn đạt tự nhiên bằng tiếng Việt\n- Chỉ sử dụng thông tin và căn cứ được cung cấp.\n- Không tự bổ sung tình tiết hoặc căn cứ pháp luật.\n- Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.\n- Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.\n- Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.\n- Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.",
        },
        {
            "role": "user",
            "content": "TASK: LEGAL_QUESTION_ANSWERING\n\nNHIỆM VỤ:\nTrả lời QUESTION dựa trên LEGAL_CONTEXT.\n\nDỮ LIỆU ĐẦU VÀO:\n- QUESTION: Câu hỏi hoặc tình huống pháp lý cần giải đáp.\n- LEGAL_CONTEXT: Tập hợp các quy định pháp luật được cung cấp.\n- citation_id: Mã trích dẫn của từng căn cứ trong LEGAL_CONTEXT.\n\nLỰA CHỌN CĂN CỨ PHÁP LUẬT:\n- Xác định vấn đề pháp lý cần giải đáp trong QUESTION.\n- Lựa chọn các quy định cần thiết từ LEGAL_CONTEXT.\n- Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu,\nsửa đổi, bổ sung và quan hệ giữa các quy định có liên quan.\n- Không sử dụng quy định ngoài LEGAL_CONTEXT.\n- Không sử dụng quy định không liên quan đến QUESTION.\n\nYÊU CẦU LẬP LUẬN:\nĐối với QUESTION hỏi về quy định pháp luật:\n- Tổng hợp các quy định liên quan để trả lời trực tiếp.\n\nĐối với QUESTION mô tả tình huống pháp lý:\n1. Trình bày các quy định và điều kiện áp dụng liên quan.\n2. Đối chiếu tình tiết trong QUESTION với các điều kiện\nvà ngoại lệ của từng quy định.\n3. Xác định hệ quả pháp lý từ kết quả đối chiếu.\n4. Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều\nquy định để giải đáp QUESTION.\n\n- Không tự bổ sung tình tiết ngoài QUESTION.\n- Không coi điều kiện pháp luật là tình tiết thực tế.\n- Nếu thiếu tình tiết, trả lời có điều kiện và nêu rõ\nnhững vấn đề chưa thể xác định.\n- Nếu LEGAL_CONTEXT không đủ căn cứ, nêu rõ giới hạn\ncủa kết luận.\n\nYÊU CẦU TRÍCH DẪN:\n- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.\n- Sử dụng citation_id tương ứng trong LEGAL_CONTEXT.\n- Đặt mã trích dẫn ngay sau nhận định được hỗ trợ.\n- Sử dụng định dạng [1], [2] hoặc [1][2].\n- Không sử dụng định dạng [1, 2].\n- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định\nphụ thuộc vào nhiều quy định.\n- Không tự tạo citation_id.\n- Trong các citation có nội dung trực tiếp hỗ trợ nhận định,\nBẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.\n- Nếu LEGAL_CONTEXT có citation cấp Điểm trực tiếp\nhỗ trợ nhận định, phải sử dụng citation cấp Điểm.\nKhông được thay thế bằng citation cấp Điều tổng quát.\n- Mỗi điều kiện pháp lý phải được gắn citation riêng\ntương ứng với quy định trực tiếp xác lập điều kiện đó.\n- Khi tổng hợp nhiều điều kiện thuộc nhiều Điểm,\nphải trích dẫn đầy đủ từng citation tương ứng.\n- Chỉ dùng citation cấp Điều khi không có citation\ncấp Khoản hoặc Điểm phù hợp.\n\nYÊU CẦU TRÌNH BÀY:\n- Trình bày câu trả lời bằng tiếng Việt tự nhiên,\nrõ ràng, đúng trọng tâm.\n- Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT\nnhưng không làm thay đổi ý nghĩa pháp lý.\n- Chỉ trích nguyên văn quy định khi cần thiết.\n- Không trích toàn bộ điều luật rồi lặp lại nội dung\ncủa các khoản, điểm thuộc điều luật đó.\n- Không lặp lại quy định, lập luận hoặc kết luận.\n- Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ\ncó ảnh hưởng đến kết luận.\n- Không thuật lại các bước xử lý hoặc liệt kê\ntoàn bộ nội dung LEGAL_CONTEXT.\n\nDưới đây là QUESTION và LEGAL_CONTEXT:\nQUESTION:\nÔng L chết tháng 6/2017, để lại một thửa đất và một chiếc xe máy. Tháng 12/2026 người con khởi kiện chia di sản. Thời hiệu chia di sản là bao lâu với từng loại tài sản?\n\nLEGAL_CONTEXT:\n[1] Điều 623 Chương XXI Phần thứ tư của Bộ luật Dân sự 2015\nNội dung: Thời hiệu thừa kế\nKhoản 1. Thời hiệu để người thừa kế yêu cầu chia di sản là 30 năm đối với bất động sản, 10 năm đối với động sản, kể từ thời điểm mở thừa kế. Hết thời hạn này thì di sản thuộc về người thừa kế đang quản lý di sản đó. Trường hợp không có người thừa kế đang quản lý di sản thì di sản được giải quyết như sau:\nĐiểm a) Di sản thuộc quyền sở hữu của người đang chiếm hữu theo quy định tại Điều 236 của Bộ luật này;\nĐiểm b) Di sản thuộc về Nhà nước, nếu không có người chiếm hữu quy định tại điểm a khoản này.\nKhoản 2. Thời hiệu để người thừa kế yêu cầu xác nhận quyền thừa kế của mình hoặc bác bỏ quyền thừa kế của người khác là 10 năm, kể từ thời điểm mở thừa kế.\nKhoản 3. Thời hiệu yêu cầu người thừa kế thực hiện nghĩa vụ về tài sản của người chết để lại là 03 năm, kể từ thời điểm mở thừa kế.\n\n[2] Điều 236 Tiểu mục 1 Mục 3 Chương XIII Phần thứ hai của Bộ luật Dân sự 2015\nNội dung: Người chiếm hữu, người được lợi về tài sản không có căn cứ pháp luật nhưng ngay tình, liên tục, công khai trong thời hạn 10 năm đối với động sản, 30 năm đối với bất động sản thì trở thành chủ sở hữu tài sản đó, kể từ thời điểm bắt đầu chiếm hữu, trừ trường hợp Bộ luật này, luật khác có liên quan quy định khác.",
        },
    ],
]


llm = LegalGradioProviderService(endpoint_url="tmtdev/bge-reranker-v2-m3-api")

for i, messages in enumerate(test_messages):
    print(30 * "=")
    print(f"Running test {i}")
    start_time = time.perf_counter()
    response = llm.generate(
        task_id=f"LEGAL_QUESTION_ANSWERING",
        messages=messages,
        api_name=legal_api_prefix,
    )
    end_time = time.perf_counter()
    print(f"Test {i} completed in {end_time - start_time:.2f} seconds.")
    print("Generated response:", response["output"])
    print(
        "Raw response:", json.dumps(response["response"], ensure_ascii=False, indent=2)
    )
