"""Regen answer cho QA thường V2 từ row và selected article context.

Service giữ nguyên question cùng metadata của row nguồn, chỉ gọi LLM sinh lại
answer, used_candidate_ids và unresolved_facts, sau đó tái sử dụng
``post_process_item`` và validator hiện có.
"""

import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.llm_client import BaseLLMClient, create_llm_client
from src.generation.models import CandidateProvision
from src.generation.qa_v2.context_adapter import (
    ArticleContextBundle,
    ContextAdapter,
)
from src.generation.qa_v2.models import (
    ItemStatus,
    QAItemV2,
    RawQAItemV2,
    ReasoningType,
    VariantType,
)
from src.generation.qa_v2.post_processor import post_process_item
from src.generation.qa_v2.validator import validate_row_v2, validate_rows
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(
    name="qa_v2_answer_regeneration",
    filename="qa_v2_answer_regeneration.log",
)

ANSWER_PROMPT_VERSION = "qa_v2.1_answer_regen"
SCENARIO_FILE = "scenario_qa.jsonl"
SCENARIO_JSON_FILE = "scenario_qa.json"
MANIFEST_FILE = "manifest.json"
VALIDATION_REPORT_FILE = "validation_report.json"
REGEN_REPORT_FILE = "regen_report.json"
REGEN_CHECKPOINT_FILE = "regen_checkpoint.json"
PROMPTS_DIR = "prompts"
RAW_RESPONSES_DIR = "raw_responses"

_MIN_REQUEST_INTERVAL_SECONDS = 5.0
_DEFAULT_MAX_PHAN_THUC_PER_ARTICLE = 10
_DEFAULT_MAX_TINH_TIET_DU_PER_ARTICLE = 2
_FATAL_ERROR_CODES = {
    "LLM_QUOTA_EXHAUSTED",
    "LLM_AUTH_FAILED",
    "LLM_PERMISSION_DENIED",
    "LLM_MODEL_NOT_FOUND",
    "MISSING_GEMINI_API_KEY",
    "MISSING_OPENAI_API_KEY",
    "MISSING_GOOGLE_GENAI",
    "MISSING_OPENAI_SDK",
    "UNSUPPORTED_LLM_PROVIDER",
}
_ANSWER_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "used_candidate_ids": {
            "type": "array",
            "items": {"type": "integer"},
        },
        "unresolved_facts": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["answer", "used_candidate_ids", "unresolved_facts"],
}

SYSTEM_PROMPT_ANSWER_REGEN = """Bạn là chuyên gia pháp lý Việt Nam, viết lại ANSWER cho một câu hỏi tình huống đã có.

NHIỆM VỤ
- Giữ nguyên QUESTION.
- Viết answer mới dựa trên dữ kiện trong question và căn cứ trong context.
- Chỉ sinh nội dung answer, used_candidate_ids và unresolved_facts.
- Chỉ dùng các căn cứ có trong provision_context; không bịa điều luật, nội dung quy phạm, số hiệu hoặc tình tiết ngoài context.

DỮ LIỆU ĐƯỢC CUNG CẤP
- question: câu hỏi tình huống cần trả lời.
- article_context: Điều trung tâm gồm citation, content, hierarchy.
- provision_context: các provision ứng viên, mỗi provision có candidate_id, node_id, citation, level, content, hierarchy.
- supporting_context: ngoại lệ và nội dung dẫn chiếu nếu có.
- few_shot_examples: mẫu tham khảo văn phong và cách trình bày.

QUY TẮC LẬP LUẬN
- Xác định vấn đề pháp lý từ question, đối chiếu dữ kiện thực tế với điều kiện của từng provision liên quan rồi mới kết luận.
- Kết luận phải xuất phát từ kết quả đối chiếu giữa dữ kiện trong question và nội dung provision, không mặc định theo hướng nào trước khi phân tích.
- Khi question thiếu dữ kiện cần thiết để xác định điều kiện đúng hay sai: không tự giả định dữ kiện còn thiếu; nêu rõ dữ kiện còn thiếu trong answer và ghi vào unresolved_facts; kết luận có điều kiện hoặc nêu chưa đủ căn cứ.
- Khi không có provision nào trong context giải quyết được câu hỏi: dùng used_candidate_ids = [], unresolved_facts = [], answer không có marker và đúng duy nhất câu: "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."
- Khi context có quy tắc chung, ngoại lệ hoặc provision được dẫn chiếu liên quan: xét đủ quan hệ giữa các provision và cite đủ các provision thực sự được dùng.
- Chỉ dùng dữ kiện liên quan đến điều kiện pháp lý; chi tiết không ảnh hưởng đến việc áp dụng provision không được dùng làm căn cứ hay đưa vào lập luận.
- Với các trường hợp còn lại: unresolved_facts = [].

CHỌN CĂN CỨ
- Thứ tự ưu tiên cấp căn cứ: Điểm > Khoản > Điều.
- Nếu một Điểm hoặc một Khoản đủ giải quyết tình huống, dùng đúng provision đó; không cite thêm Điều chứa nó.
- Nếu tình huống thực sự cần nhiều provision, dùng đủ từng provision cần thiết và trình bày mỗi provision thành một khối riêng.
- Không dùng provision không liên quan đến câu hỏi.
- Marker [n] phải đúng chính xác với candidate_id của provision được dùng; không đánh số lại theo thứ tự xuất hiện trong answer.
- used_candidate_ids phải khớp chính xác tập candidate_id xuất hiện trong marker [n] của answer: không thừa, không thiếu, không trùng.
- Ghi citation đúng nguyên văn trường citation của provision được dùng, kèm marker [n].

MARKER TRÍCH DẪN
- Mỗi căn cứ dùng marker [n] riêng.
- Cấm viết gộp nhiều marker trong cùng một ngoặc: [1, 2], [1,2], [1, 2, 3], [1; 2], [1, 2, 3, n].
- Khi một nhận định cần nhiều marker, đặt liền nhau theo dạng [1][2][3].

CẤU TRÚC ANSWER
Mỗi căn cứ trình bày thành một khối riêng theo thứ tự áp dụng:

Căn cứ: <citation nguyên văn> [n].
Nội dung: <nội dung ngắn của đúng căn cứ đó>.
Đối chiếu tình tiết: <đối chiếu dữ kiện trong question với điều kiện của đúng căn cứ đó>.

- Với một căn cứ, trình bày một khối rồi kết thúc bằng Kết luận.
- Với nhiều căn cứ, lặp lại đủ ba dòng trên cho từng căn cứ; nội dung và đối chiếu tình tiết của căn cứ nào đặt trong khối của căn cứ đó.
- Không dồn toàn bộ citation lên đầu rồi mới trình bày nội dung.
- Không gộp nội dung của nhiều căn cứ thành một đoạn rồi đặt marker liên tiếp ở cuối.
- Nội dung phải trung thành với content của provision, không thêm bớt điều kiện, ngoại lệ hoặc hệ quả.
- Kết thúc answer bằng dòng:

Kết luận: <kết luận trực tiếp cho câu hỏi>.

- Khi từng căn cứ đã có marker, dòng Kết luận có thể không kèm marker; nếu nhắc lại nhiều căn cứ thì viết [1][2].
- Answer dùng đủ bốn nhãn: Căn cứ, Nội dung, Đối chiếu tình tiết, Kết luận.
- Khi cần nhiều bước suy luận, các khối căn cứ xếp theo trình tự suy luận; khối sau dùng kết quả đối chiếu của khối trước để phân tích tiếp. Diễn đạt nối bước tự nhiên.
Đây là mẫu nếu áp dụng nhiều căn cứ suy luận giữa các điều luật, có thể trình bày tự nhiên

Căn cứ Điểm c Khoản 1 Điều 423 Bộ luật Dân sự 2015 [5], một bên có quyền hủy bỏ hợp đồng và không phải bồi thường thiệt hại trong trường hợp khác do luật quy định. 
Đối chiếu tình tiết:Vì tình huống phát sinh trường hợp luật chuyên ngành cho phép hủy bỏ, bà Mai có căn cứ hợp pháp để thực hiện quyền hủy bỏ hợp đồng [5].
Tuy nhiên, Khoản 3 Điều 423 Bộ luật Dân sự 2015 [7] quy định bên hủy bỏ hợp đồng phải thông báo ngay cho bên kia biết, nếu không thông báo mà gây thiệt hại thì phải bồi thường. 
Đối chiếu tình tiết: Do bà Mai không thông báo ngay và đã gây thiệt hại cho ông Tuấn, bà vẫn phát sinh nghĩa vụ bồi thường [7].
Kết luận: Bà Mai có quyền hủy bỏ hợp đồng nhưng phải bồi thường thiệt hại do vi phạm nghĩa vụ thông báo

OUTPUT
Chỉ trả về JSON object hợp lệ, không markdown, không giải thích ngoài JSON, đúng 3 field:

{
  "answer": "...",
  "used_candidate_ids": [1],
  "unresolved_facts": []
}

Không xuất thêm field khác."""

USER_PROMPT_TEMPLATE_ANSWER_REGEN = """question:
{question}

article_context:
{article_context}

provision_context:
{provision_context}

supporting_context:
{supporting_context}

few_shot_examples:
{few_shot_examples}

YÊU CẦU
- Viết lại answer cho đúng question và căn cứ được cung cấp.
- Căn cứ lấy từ provision_context, dùng đúng candidate_id làm marker [n].
- Trình bày theo cấu trúc và quy tắc trong system prompt.
- Trả về JSON đúng 3 field answer, used_candidate_ids, unresolved_facts."""

DEFAULT_FEW_SHOT_ANSWER_EXAMPLES: list[dict[str, object]] = [
    {
        "article_context": {
            "article_id": "BLDS_2015_D21",
            "node_id": "BLDS_2015_D21",
            "citation": "Điều 21 Bộ luật Dân sự 2015",
            "content": "Người chưa thành niên\nKhoản 1. Người chưa thành niên là người chưa đủ mười tám tuổi.\nKhoản 2. Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.\nKhoản 3. Người từ đủ sáu tuổi đến chưa đủ mười lăm tuổi khi xác lập, thực hiện giao dịch dân sự phải được người đại diện theo pháp luật đồng ý, trừ giao dịch dân sự phục vụ nhu cầu sinh hoạt hàng ngày phù hợp với lứa tuổi.\nKhoản 4. Người từ đủ mười lăm tuổi đến chưa đủ mười tám tuổi tự mình xác lập, thực hiện giao dịch dân sự, trừ giao dịch dân sự liên quan đến bất động sản, động sản phải đăng ký và giao dịch dân sự khác theo quy định của luật phải được người đại diện theo pháp luật đồng ý.",
            "topic": "....",
            "description": "....",
        },
        "provision_context": [
            {
                "candidate_id": 1,
                "node_id": "BLDS_2015_D21",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Điều 21 Bộ luật Dân sự 2015",
                "level": "article",
                "content": "Người chưa thành niên\nKhoản 1. Người chưa thành niên là người chưa đủ mười tám tuổi.\nKhoản 2. Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.\nKhoản 3. Người từ đủ sáu tuổi đến chưa đủ mười lăm tuổi khi xác lập, thực hiện giao dịch dân sự phải được người đại diện theo pháp luật đồng ý, trừ giao dịch dân sự phục vụ nhu cầu sinh hoạt hàng ngày phù hợp với lứa tuổi.\nKhoản 4. Người từ đủ mười lăm tuổi đến chưa đủ mười tám tuổi tự mình xác lập, thực hiện giao dịch dân sự, trừ giao dịch dân sự liên quan đến bất động sản, động sản phải đăng ký và giao dịch dân sự khác theo quy định của luật phải được người đại diện theo pháp luật đồng ý.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 2,
                "node_id": "BLDS_2015_D21_K1",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 1 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Người chưa thành niên là người chưa đủ mười tám tuổi.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 3,
                "node_id": "BLDS_2015_D21_K2",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 2 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 4,
                "node_id": "BLDS_2015_D21_K3",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 3 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Người từ đủ sáu tuổi đến chưa đủ mười lăm tuổi khi xác lập, thực hiện giao dịch dân sự phải được người đại diện theo pháp luật đồng ý, trừ giao dịch dân sự phục vụ nhu cầu sinh hoạt hàng ngày phù hợp với lứa tuổi.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 5,
                "node_id": "BLDS_2015_D21_K4",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 4 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Người từ đủ mười lăm tuổi đến chưa đủ mười tám tuổi tự mình xác lập, thực hiện giao dịch dân sự, trừ giao dịch dân sự liên quan đến bất động sản, động sản phải đăng ký và giao dịch dân sự khác theo quy định của luật phải được người đại diện theo pháp luật đồng ý.",
                "hierarchy": "{...}",
            },
        ],
        "supporting_context": [],
        "question": "Bé Nam mới tròn 4 tuổi được bố mẹ dẫn ra cửa hàng đồ chơi và tự mình chọn mua một bộ xếp hình bằng nhựa trị giá 50 nghìn đồng bằng tiền lì xì. Giao dịch mua bán này do ai xác lập?",
        "response": {
            "answer": (
                "Căn cứ: Khoản 2 Điều 21 Bộ luật Dân sự 2015 [3].\n"
                "Nội dung: Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện "
                "theo pháp luật của người đó xác lập, thực hiện.\n"
                "Đối chiếu tình tiết: Bé Nam mới tròn 4 tuổi nên chưa đủ sáu tuổi; việc bé "
                "tự chọn mua bộ xếp hình không do người đại diện theo pháp luật xác lập, thực hiện.\n"
                "Kết luận: Giao dịch mua bộ xếp hình phải do người đại diện theo pháp luật "
                "của bé Nam xác lập, thực hiện [3]."
            ),
            "used_candidate_ids": [3],
            "unresolved_facts": [],
        },
    },
    {
        "article_context": {
            "article_id": "BLDS_2015_D21",
            "node_id": "BLDS_2015_D21",
            "citation": "Điều 21 Bộ luật Dân sự 2015",
            "content": "Người chưa thành niên\nKhoản 1. Người chưa thành niên là người chưa đủ mười tám tuổi.\nKhoản 2. Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.\nKhoản 3. Người từ đủ sáu tuổi đến chưa đủ mười lăm tuổi khi xác lập, thực hiện giao dịch dân sự phải được người đại diện theo pháp luật đồng ý, trừ giao dịch dân sự phục vụ nhu cầu sinh hoạt hàng ngày phù hợp với lứa tuổi.\nKhoản 4. Người từ đủ mười lăm tuổi đến chưa đủ mười tám tuổi tự mình xác lập, thực hiện giao dịch dân sự, trừ giao dịch dân sự liên quan đến bất động sản, động sản phải đăng ký và giao dịch dân sự khác theo quy định của luật phải được người đại diện theo pháp luật đồng ý.",
            "topic": "....",
            "description": "....",
        },
        "provision_context": [
            {
                "candidate_id": 1,
                "node_id": "BLDS_2015_D21",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Điều 21 Bộ luật Dân sự 2015",
                "level": "article",
                "content": "Người chưa thành niên\nKhoản 1. Người chưa thành niên là người chưa đủ mười tám tuổi.\nKhoản 2. Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.\nKhoản 3. Người từ đủ sáu tuổi đến chưa đủ mười lăm tuổi khi xác lập, thực hiện giao dịch dân sự phải được người đại diện theo pháp luật đồng ý, trừ giao dịch dân sự phục vụ nhu cầu sinh hoạt hàng ngày phù hợp với lứa tuổi.\nKhoản 4. Người từ đủ mười lăm tuổi đến chưa đủ mười tám tuổi tự mình xác lập, thực hiện giao dịch dân sự, trừ giao dịch dân sự liên quan đến bất động sản, động sản phải đăng ký và giao dịch dân sự khác theo quy định của luật phải được người đại diện theo pháp luật đồng ý.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 2,
                "node_id": "BLDS_2015_D21_K1",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 1 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Người chưa thành niên là người chưa đủ mười tám tuổi.",
                "hierarchy": "{...}",
            },
            {
                "candidate_id": 3,
                "node_id": "BLDS_2015_D21_K2",
                "document_id": "BLDS_2015",
                "document_name": "Bộ luật Dân sự 2015",
                "citation": "Khoản 2 Điều 21 Bộ luật Dân sự 2015",
                "level": "clause",
                "content": "Giao dịch dân sự của người chưa đủ sáu tuổi do người đại diện theo pháp luật của người đó xác lập, thực hiện.",
                "hierarchy": "{...}",
            },
        ],
        "supporting_context": [],
        "question": "Hoàng năm nay 16 tuổi đi làm thêm tại một quán cà phê ở quận 7 và bị chủ quán trả lương thấp hơn mức lương tối thiểu vùng. Hoàng có được yêu cầu chủ quán trả bù tiền lương và mức xử phạt đối với quán cà phê là bao nhiêu?",
        "response": {
            "answer": "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.",
            "used_candidate_ids": [],
            "unresolved_facts": [],
        },
    },
]


def run_answer_regeneration_v2(
    source_dir: Path,
    output_dir: Path,
    context_file: Path,
    row_ids: Optional[list[str]] = None,
    article_ids: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
    variant_types: Optional[list[str]] = None,
    limit: Optional[int] = None,
    max_phan_thuc_per_article: Optional[int] = _DEFAULT_MAX_PHAN_THUC_PER_ARTICLE,
    max_tinh_tiet_du_per_article: Optional[int] = (
        _DEFAULT_MAX_TINH_TIET_DU_PER_ARTICLE
    ),
    max_retries: int = 3,
    resume: bool = True,
    dry_run: bool = True,
) -> dict[str, object]:
    """Chạy regen answer QA V2 theo tham số CLI.

    Args:
        source_dir: Thư mục dataset nguồn chứa ``scenario_qa.jsonl``.
        output_dir: Thư mục output mới dạng ``generated_<run_name>``.
        context_file: Đường dẫn selected article context.
        row_ids: Danh sách row id cần regen.
        article_ids: Danh sách article_id cần regen.
        statuses: Danh sách status row cần regen.
        variant_types: Danh sách variant_type cần regen.
        limit: Giới hạn số row xử lý.
        max_phan_thuc_per_article: Tối đa số PHAN_THUC mỗi Article trong output.
        max_tinh_tiet_du_per_article: Tối đa số TINH_TIET_DU mỗi Article trong output.
        max_retries: Số lần gọi LLM tối đa cho mỗi row.
        resume: Tiếp tục từ output/checkpoint hiện có.
        dry_run: Chỉ trả về danh sách row được chọn, không gọi LLM.

    Returns:
        dict[str, object]: Tóm tắt kết quả chạy.
    """
    settings = get_settings()
    service = AnswerRegenerationService(
        source_dir=source_dir,
        output_dir=output_dir,
        context_file=context_file,
        settings=settings,
    )
    return service.run(
        row_ids=row_ids,
        article_ids=article_ids,
        statuses=statuses,
        variant_types=variant_types,
        limit=limit,
        max_phan_thuc_per_article=max_phan_thuc_per_article,
        max_tinh_tiet_du_per_article=max_tinh_tiet_du_per_article,
        max_retries=max_retries,
        resume=resume,
        dry_run=dry_run,
    )


class AnswerRegenerationService:
    """Service regen answer QA V2 có checkpoint/resume theo row."""

    def __init__(
        self,
        source_dir: Path,
        output_dir: Path,
        context_file: Path,
        settings: Optional[Settings] = None,
    ) -> None:
        """Khởi tạo service và adapter context.

        Args:
            source_dir: Thư mục dataset nguồn.
            output_dir: Thư mục output regen.
            context_file: Đường dẫn selected article context.
            settings: Cấu hình hệ thống; nếu None dùng get_settings().
        """
        self.source_dir = source_dir
        self.output_dir = output_dir
        self.context_file = context_file
        self.settings = settings or get_settings()
        self.adapter = ContextAdapter(context_path=context_file)
        self._bundles: dict[str, ArticleContextBundle] = {}
        self._llm_client: Optional[BaseLLMClient] = None

    def run(
        self,
        row_ids: Optional[list[str]] = None,
        article_ids: Optional[list[str]] = None,
        statuses: Optional[list[str]] = None,
        variant_types: Optional[list[str]] = None,
        limit: Optional[int] = None,
        max_phan_thuc_per_article: Optional[int] = _DEFAULT_MAX_PHAN_THUC_PER_ARTICLE,
        max_tinh_tiet_du_per_article: Optional[int] = (
            _DEFAULT_MAX_TINH_TIET_DU_PER_ARTICLE
        ),
        max_retries: int = 3,
        resume: bool = True,
        dry_run: bool = True,
    ) -> dict[str, object]:
        """Thực thi một lượt regen answer.

        Args:
            row_ids: Danh sách row id cần regen.
            article_ids: Danh sách article_id cần regen.
            statuses: Danh sách status row cần regen.
            variant_types: Danh sách variant_type cần regen.
            limit: Giới hạn số row xử lý.
            max_phan_thuc_per_article: Tối đa số PHAN_THUC mỗi Article trong output.
            max_tinh_tiet_du_per_article: Tối đa số TINH_TIET_DU mỗi Article trong output.
            max_retries: Số lần gọi LLM tối đa cho mỗi row.
            resume: Tiếp tục từ output/checkpoint hiện có.
            dry_run: Chỉ trả về danh sách row được chọn, không gọi LLM.

        Returns:
            dict[str, object]: Tóm tắt kết quả chạy.
        """
        if max_retries < 1:
            raise CustomException(
                message="--max-retries phải >= 1.",
                status_code=400,
                error_code="INVALID_MAX_RETRIES",
            )
        if max_phan_thuc_per_article is not None and max_phan_thuc_per_article < 0:
            raise CustomException(
                message="--max-phan-thuc-per-article phải >= 0.",
                status_code=400,
                error_code="INVALID_MAX_PHAN_THUC",
            )
        if (
            max_tinh_tiet_du_per_article is not None
            and max_tinh_tiet_du_per_article < 0
        ):
            raise CustomException(
                message="--max-tinh-tiet-du-per-article phải >= 0.",
                status_code=400,
                error_code="INVALID_MAX_TINH_TIET_DU",
            )
        source_rows = self._load_source_rows()
        selected_rows = self._select_rows(
            rows=source_rows,
            row_ids=row_ids,
            article_ids=article_ids,
            statuses=statuses,
            variant_types=variant_types,
            limit=limit,
            max_phan_thuc_per_article=max_phan_thuc_per_article,
            max_tinh_tiet_du_per_article=max_tinh_tiet_du_per_article,
        )
        if dry_run:
            return self._build_dry_run_result(
                source_rows=source_rows,
                selected_rows=selected_rows,
                filters={
                    "row_ids": row_ids,
                    "article_ids": article_ids,
                    "statuses": statuses,
                    "variant_types": variant_types,
                    "limit": limit,
                    "max_phan_thuc_per_article": max_phan_thuc_per_article,
                    "max_tinh_tiet_du_per_article": max_tinh_tiet_du_per_article,
                },
            )

        self._validate_output_dir()
        self._bundles = self.adapter.build_bundles()
        self._prepare_output_dir(resume=resume)
        checkpoint = self._load_or_create_checkpoint(resume=resume)
        output_rows = self._load_working_rows(
            source_rows=selected_rows,
            resume=resume,
        )
        self._save_prompt_snapshot()

        start_time = time.perf_counter()
        processed_rows = 0
        skipped_rows = 0
        llm_attempts = 0
        fallback_rows = 0
        errors_count = 0
        selected_status_before = _count_statuses(selected_rows)
        selected_status_after: dict[str, int] = {"ok": 0, "warning": 0, "failed": 0}
        stop_reason: Optional[str] = None

        for loop_index, source_row in enumerate(selected_rows, start=1):
            row_id = str(source_row.get("id", ""))
            if resume and self._is_checkpoint_done(
                checkpoint=checkpoint,
                row_id=row_id,
            ):
                skipped_rows += 1
                existing = self._find_row(rows=output_rows, row_id=row_id)
                if existing is not None:
                    status = str(existing.get("status", "failed"))
                    selected_status_after[status] = (
                        selected_status_after.get(status, 0) + 1
                    )
                print(
                    f"[{loop_index}/{len(selected_rows)}] Bỏ qua {row_id}: đã xử lý",
                    flush=True,
                )
                continue

            article_id = str(source_row.get("article_id", ""))
            article = self.adapter.get_article(article_id=article_id)
            bundle = self._bundles.get(article_id)
            if bundle is None:
                bundle = self.adapter.build_bundle(article=article)
                self._bundles[article_id] = bundle

            print(
                f"[{loop_index}/{len(selected_rows)}] {row_id} "
                f"({source_row.get('variant_type')}): regen answer...",
                flush=True,
            )
            new_row, attempts, fallback, fatal_message = self._regenerate_row(
                source_row=source_row,
                bundle=bundle,
                article=article,
                max_retries=max_retries,
            )
            llm_attempts += attempts
            processed_rows += 1
            if fallback:
                fallback_rows += 1
            if fatal_message is not None:
                stop_reason = fatal_message
                errors_count += 1
            output_rows = self._replace_row(
                rows=output_rows,
                row_id=row_id,
                new_row=new_row,
            )
            status_after = str(new_row.get("status", "failed"))
            selected_status_after[status_after] = (
                selected_status_after.get(status_after, 0) + 1
            )
            self._mark_checkpoint_done(
                checkpoint=checkpoint,
                row_id=row_id,
                status=status_after,
            )
            self._save_checkpoint(checkpoint=checkpoint)
            self._save_rows(rows=output_rows)
            if stop_reason is not None:
                LOGGER.warning("Dừng sớm do lỗi fatal: %s", stop_reason)
                break

        final_rows = self._build_final_rows(
            source_rows=selected_rows,
            output_rows=output_rows,
        )
        validation_report = validate_rows(rows=final_rows, bundles=self._bundles)
        final_rows = self._apply_validation_statuses(
            rows=final_rows,
            validation_report=validation_report,
        )
        self._save_rows(rows=final_rows)
        FileUtil.save_json_object(
            data=validation_report,
            dir=self.output_dir,
            file_name=VALIDATION_REPORT_FILE,
        )
        self._save_manifest(rows=final_rows, validation_report=validation_report)
        self._save_checkpoint(checkpoint=checkpoint)

        report: dict[str, object] = {
            "contract": "GENERATED_QA_V2",
            "schema_version": "2.1",
            "prompt_version": ANSWER_PROMPT_VERSION,
            "source_dir": str(self.source_dir),
            "output_dir": str(self.output_dir),
            "context_file": str(self.context_file),
            "generated_at": _now_iso(),
            "filters": {
                "row_ids": row_ids,
                "article_ids": article_ids,
                "statuses": statuses,
                "variant_types": variant_types,
                "limit": limit,
                "max_phan_thuc_per_article": max_phan_thuc_per_article,
                "max_tinh_tiet_du_per_article": max_tinh_tiet_du_per_article,
            },
            "total_source_rows": len(source_rows),
            "selected_rows": len(selected_rows),
            "filtered_out_rows": len(source_rows) - len(final_rows),
            "processed_rows": processed_rows,
            "skipped_rows": skipped_rows,
            "llm_attempts": llm_attempts,
            "fallback_rows": fallback_rows,
            "errors_count": errors_count,
            "stop_reason": stop_reason,
            "selected_status_before": selected_status_before,
            "selected_status_after": selected_status_after,
            "final_status_counts": validation_report.get("status_counts", {}),
            "duration_seconds": round(time.perf_counter() - start_time, 2),
        }
        FileUtil.save_json_object(
            data=report,
            dir=self.output_dir,
            file_name=REGEN_REPORT_FILE,
        )
        LOGGER.info(
            "Regen answer QA V2 xong: processed=%s skipped=%s fallback=%s attempts=%s.",
            processed_rows,
            skipped_rows,
            fallback_rows,
            llm_attempts,
        )
        return report

    def _load_source_rows(self) -> list[dict[str, object]]:
        """Đọc toàn bộ row từ dataset nguồn.

        Returns:
            list[dict[str, object]]: Danh sách row nguồn.

        Raises:
            CustomException: Khi không tìm thấy file dataset nguồn.
        """
        source_path = self.source_dir / SCENARIO_FILE
        if not source_path.exists():
            raise CustomException(
                message=f"Không tìm thấy dataset nguồn: {source_path}",
                status_code=404,
                error_code="SOURCE_DATASET_NOT_FOUND",
            )
        return FileUtil.load_jsonl_file(file_path=source_path)

    def _select_rows(
        self,
        rows: list[dict[str, object]],
        row_ids: Optional[list[str]],
        article_ids: Optional[list[str]],
        statuses: Optional[list[str]],
        variant_types: Optional[list[str]],
        limit: Optional[int],
        max_phan_thuc_per_article: Optional[int],
        max_tinh_tiet_du_per_article: Optional[int],
    ) -> list[dict[str, object]]:
        """Lọc danh sách row cần regen theo tham số CLI và giới hạn biến thể.

        Args:
            rows: Danh sách row nguồn.
            row_ids: Danh sách row id cần lấy.
            article_ids: Danh sách article_id cần lấy.
            statuses: Danh sách status cần lấy.
            variant_types: Danh sách variant_type cần lấy.
            limit: Giới hạn số row.
            max_phan_thuc_per_article: Tối đa số PHAN_THUC mỗi Article.
            max_tinh_tiet_du_per_article: Tối đa số TINH_TIET_DU mỗi Article.

        Returns:
            list[dict[str, object]]: Danh sách row được chọn.
        """
        row_id_set = set(row_ids) if row_ids else None
        article_id_set = set(article_ids) if article_ids else None
        status_set = set(statuses) if statuses else None
        variant_set = set(variant_types) if variant_types else None
        variant_counts: dict[tuple[str, str], int] = {}
        selected: list[dict[str, object]] = []
        for row in rows:
            if row_id_set is not None and str(row.get("id", "")) not in row_id_set:
                continue
            if (
                article_id_set is not None
                and str(row.get("article_id", "")) not in article_id_set
            ):
                continue
            if status_set is not None and str(row.get("status", "")) not in status_set:
                continue
            variant_type = str(row.get("variant_type", ""))
            if variant_set is not None and variant_type not in variant_set:
                continue
            article_id = str(row.get("article_id", ""))
            cap = self._variant_cap(
                variant_type=variant_type,
                max_phan_thuc_per_article=max_phan_thuc_per_article,
                max_tinh_tiet_du_per_article=max_tinh_tiet_du_per_article,
            )
            if cap is not None:
                count_key = (article_id, variant_type)
                current_count = variant_counts.get(count_key, 0)
                if current_count >= cap:
                    continue
                variant_counts[count_key] = current_count + 1
            selected.append(row)
            if limit is not None and len(selected) >= limit:
                break
        return selected

    def _variant_cap(
        self,
        variant_type: str,
        max_phan_thuc_per_article: Optional[int],
        max_tinh_tiet_du_per_article: Optional[int],
    ) -> Optional[int]:
        """Trả về giới hạn số row theo variant và Article.

        Args:
            variant_type: Loại biến thể của row.
            max_phan_thuc_per_article: Tối đa số PHAN_THUC mỗi Article.
            max_tinh_tiet_du_per_article: Tối đa số TINH_TIET_DU mỗi Article.

        Returns:
            Optional[int]: Giới hạn cần áp dụng hoặc None.
        """
        if variant_type == VariantType.PHAN_THUC.value:
            return max_phan_thuc_per_article
        if variant_type == VariantType.TINH_TIET_DU.value:
            return max_tinh_tiet_du_per_article
        return None

    def _build_dry_run_result(
        self,
        source_rows: list[dict[str, object]],
        selected_rows: list[dict[str, object]],
        filters: dict[str, object],
    ) -> dict[str, object]:
        """Tạo kết quả dry-run, không gọi LLM và không ghi file.

        Args:
            source_rows: Toàn bộ row nguồn.
            selected_rows: Các row được chọn.
            filters: Bộ lọc đã dùng.

        Returns:
            dict[str, object]: Tóm tắt dry-run.
        """
        return {
            "mode": "dry-run",
            "source_dir": str(self.source_dir),
            "output_dir": str(self.output_dir),
            "context_file": str(self.context_file),
            "filters": filters,
            "total_source_rows": len(source_rows),
            "selected_rows": len(selected_rows),
            "filtered_out_rows": len(source_rows) - len(selected_rows),
            "by_status": _count_statuses(selected_rows),
            "by_variant_type": _count_values(
                rows=selected_rows,
                key="variant_type",
            ),
            "row_ids": [str(row.get("id", "")) for row in selected_rows],
        }

    def _validate_output_dir(self) -> None:
        """Kiểm tra output_dir theo quy ước generated_*.

        Raises:
            CustomException: Khi tên thư mục output không hợp lệ.
        """
        if not self.output_dir.name.startswith("generated_"):
            raise CustomException(
                message=(
                    "output-dir phải là thư mục con dạng generated_<run_name> "
                    "dưới backend/data/datasets/qa/v2/."
                ),
                status_code=400,
                error_code="INVALID_OUTPUT_DIR",
            )

    def _prepare_output_dir(self, resume: bool) -> None:
        """Kiểm tra trạng thái output trước khi ghi.

        Args:
            resume: Có cho phép resume hay không.

        Raises:
            CustomException: Khi output đã có dữ liệu nhưng không resume.
        """
        existing_files = [
            path
            for path in (
                self.output_dir / SCENARIO_FILE,
                self.output_dir / REGEN_CHECKPOINT_FILE,
            )
            if path.exists()
        ]
        if existing_files and not resume:
            raise CustomException(
                message=(
                    "Output dir đã có dữ liệu; không xóa khi dùng --no-resume. "
                    "Hãy chọn thư mục generated_* mới."
                ),
                status_code=409,
                error_code="OUTPUT_DIR_NOT_EMPTY",
            )

    def _load_or_create_checkpoint(self, resume: bool) -> dict[str, object]:
        """Đọc hoặc tạo checkpoint regen theo row.

        Args:
            resume: Có resume từ checkpoint hay không.

        Returns:
            dict[str, object]: Dữ liệu checkpoint.

        Raises:
            CustomException: Khi checkpoint/output không nhất quán hoặc sai định dạng.
        """
        checkpoint_path = self.output_dir / REGEN_CHECKPOINT_FILE
        scenario_path = self.output_dir / SCENARIO_FILE
        if checkpoint_path.exists():
            data = FileUtil.load_json_file(file_path=checkpoint_path)
            if not isinstance(data, dict):
                raise CustomException(
                    message=f"Checkpoint không hợp lệ: {checkpoint_path}",
                    status_code=400,
                    error_code="INVALID_REGEN_CHECKPOINT",
                )
            return data
        if resume and scenario_path.exists():
            raise CustomException(
                message=(
                    "Có scenario_qa.jsonl nhưng thiếu regen_checkpoint.json; "
                    "không thể resume an toàn."
                ),
                status_code=409,
                error_code="OUTPUT_STATE_INCONSISTENT",
            )
        return {
            "contract": "GENERATED_QA_V2",
            "schema_version": "2.1",
            "prompt_version": ANSWER_PROMPT_VERSION,
            "source_dir": str(self.source_dir),
            "output_dir": str(self.output_dir),
            "context_file": str(self.context_file),
            "rows": {},
        }

    def _load_working_rows(
        self,
        source_rows: list[dict[str, object]],
        resume: bool,
    ) -> list[dict[str, object]]:
        """Chuẩn bị danh sách row làm việc từ output resume hoặc nguồn.

        Args:
            source_rows: Danh sách row nguồn.
            resume: Có dùng output hiện có hay không.

        Returns:
            list[dict[str, object]]: Danh sách row làm việc.
        """
        scenario_path = self.output_dir / SCENARIO_FILE
        if resume and scenario_path.exists():
            existing_rows = FileUtil.load_jsonl_file(file_path=scenario_path)
            existing_map = {str(row.get("id", "")): row for row in existing_rows}
            working: list[dict[str, object]] = []
            for source_row in source_rows:
                row_id = str(source_row.get("id", ""))
                working.append(deepcopy(existing_map.get(row_id, source_row)))
            return working
        return [deepcopy(row) for row in source_rows]

    def _save_prompt_snapshot(self) -> None:
        """Lưu snapshot prompt và few-shot vào thư mục output."""
        prompts_dir = self.output_dir / PROMPTS_DIR
        FileUtil.save_text_file(
            content=SYSTEM_PROMPT_ANSWER_REGEN,
            dir=prompts_dir,
            file_name="system_prompt.txt",
        )
        FileUtil.save_text_file(
            content=USER_PROMPT_TEMPLATE_ANSWER_REGEN,
            dir=prompts_dir,
            file_name="user_prompt_template.txt",
        )
        FileUtil.save_json_file(
            data=DEFAULT_FEW_SHOT_ANSWER_EXAMPLES,
            dir=prompts_dir,
            file_name="few_shot_examples.json",
        )

    def _get_llm_client(self) -> BaseLLMClient:
        """Tạo LLM client một lần khi cần gọi API.

        Returns:
            BaseLLMClient: Client theo cấu hình.
        """
        if self._llm_client is None:
            client_settings = self.settings.model_copy(
                update={
                    "llm_max_retries": 1,
                    "llm_min_request_interval_seconds": max(
                        self.settings.llm_min_request_interval_seconds,
                        _MIN_REQUEST_INTERVAL_SECONDS,
                    ),
                }
            )
            self._llm_client = create_llm_client(settings=client_settings)
        return self._llm_client

    def _regenerate_row(
        self,
        source_row: dict[str, object],
        bundle: ArticleContextBundle,
        article: dict[str, object],
        max_retries: int,
    ) -> tuple[dict[str, object], int, bool, Optional[str]]:
        """Gọi LLM và validate để tạo row answer mới cho một row.

        Args:
            source_row: Row nguồn.
            bundle: Context bundle của Article.
            article: Article gốc trong context.
            max_retries: Số lần thử tối đa.

        Returns:
            tuple[dict[str, object], int, bool, Optional[str]]:
                Row kết quả, số lần gọi LLM, cờ fallback, lỗi fatal nếu có.
        """
        source_validation = validate_row_v2(
            raw_row=source_row,
            bundle=bundle,
        )
        source_rank = _status_rank(status=str(source_validation["status"]))
        best_row: Optional[dict[str, object]] = None
        best_rank = 3
        best_failed_count = 10**9
        best_reason_count = 10**9
        attempts = 0
        fatal_message: Optional[str] = None
        prompt = self._build_user_prompt(row=source_row, bundle=bundle)

        row_id = str(source_row.get("id", ""))
        for attempt_index in range(1, max_retries + 1):
            attempts += 1
            attempt_number = int(source_row.get("attempt", 1)) + attempt_index
            raw_file_name = f"{row_id}_attempt{attempt_number}.json"
            LOGGER.info(
                "Regen %s: gọi LLM lần %s/%s (attempt=%s)",
                row_id,
                attempt_index,
                max_retries,
                attempt_number,
            )
            try:
                client = self._get_llm_client()
                data = client.generate_json(
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT_ANSWER_REGEN,
                    response_schema=_ANSWER_RESPONSE_SCHEMA,
                )
                FileUtil.save_json_object(
                    data={
                        "attempt": attempt_number,
                        "status": "success",
                        "generated_at": _now_iso(),
                        "row_id": source_row.get("id"),
                        "response": data,
                    },
                    dir=self.output_dir / RAW_RESPONSES_DIR,
                    file_name=raw_file_name,
                )
                candidate_row = self._build_regenerated_row(
                    source_row=source_row,
                    response=data,
                    bundle=bundle,
                    article=article,
                    attempt=attempt_number,
                )
                validation = validate_row_v2(
                    raw_row=candidate_row,
                    bundle=bundle,
                )
                candidate_row["status"] = validation["status"]
                candidate_row["status_reasons"] = validation["status_reasons"]
                candidate_rank = _status_rank(status=str(validation["status"]))
                failed_count = _count_reason_level(
                    reasons=validation.get("status_reasons", []),
                    level="failed",
                )
                reason_count = len(validation.get("status_reasons", []))
                if candidate_rank < best_rank or (
                    candidate_rank == best_rank
                    and (
                        failed_count < best_failed_count
                        or (
                            failed_count == best_failed_count
                            and reason_count < best_reason_count
                        )
                    )
                ):
                    best_row = candidate_row
                    best_rank = candidate_rank
                    best_failed_count = failed_count
                    best_reason_count = reason_count
                reason_codes = [
                    str(reason.get("code", ""))
                    for reason in validation.get("status_reasons", [])
                    if isinstance(reason, dict)
                ]
                if validation["status"] != ItemStatus.OK.value:
                    LOGGER.warning(
                        "Regen %s attempt=%s validator status=%s reasons=%s",
                        row_id,
                        attempt_number,
                        validation["status"],
                        reason_codes,
                    )
                LOGGER.info(
                    "Regen %s attempt=%s không retry vì LLM trả thành công.",
                    row_id,
                    attempt_number,
                )
                break
            except Exception as exc:
                error_code = str(getattr(exc, "error_code", "LLM_GENERATION_FAILED"))
                FileUtil.save_json_object(
                    data={
                        "attempt": attempt_number,
                        "status": "error",
                        "generated_at": _now_iso(),
                        "row_id": source_row.get("id"),
                        "error_code": error_code,
                        "error": str(exc),
                    },
                    dir=self.output_dir / RAW_RESPONSES_DIR,
                    file_name=raw_file_name,
                )
                if error_code in _FATAL_ERROR_CODES:
                    fatal_message = str(exc)
                    LOGGER.error(
                        "Regen %s attempt=%s lỗi fatal %s, dừng: %s",
                        row_id,
                        attempt_number,
                        error_code,
                        exc,
                    )
                    break
                if attempt_index < max_retries:
                    LOGGER.warning(
                        "Retry %s: attempt=%s lỗi %s lần %s/%s, thử lại: %s",
                        row_id,
                        attempt_number,
                        error_code,
                        attempt_index,
                        max_retries,
                        exc,
                    )
                else:
                    LOGGER.warning(
                        "Regen %s attempt=%s lỗi %s, hết lượt retry: %s",
                        row_id,
                        attempt_number,
                        error_code,
                        exc,
                    )

        if best_row is None:
            LOGGER.warning(
                "Fallback %s về row nguồn vì không có response LLM hợp lệ.",
                row_id,
            )
            return deepcopy(source_row), attempts, True, fatal_message
        if best_rank > source_rank:
            LOGGER.warning(
                "Fallback %s về row nguồn vì row mới tệ hơn (rank %s > %s).",
                row_id,
                best_rank,
                source_rank,
            )
            return deepcopy(source_row), attempts, True, fatal_message
        return best_row, attempts, False, fatal_message

    def _build_user_prompt(
        self,
        row: dict[str, object],
        bundle: ArticleContextBundle,
    ) -> str:
        """Dựng user prompt answer regen cho một row.

        Args:
            row: Row nguồn.
            bundle: Context bundle của Article.

        Returns:
            str: User prompt hoàn chỉnh.
        """
        provision_payload = [
            _provision_payload(candidate=candidate) for candidate in bundle.candidates
        ]
        replacements = {
            "{question}": str(row.get("question", "")),
            "{article_context}": json.dumps(
                bundle.article_context,
                ensure_ascii=False,
            ),
            "{provision_context}": json.dumps(
                provision_payload,
                ensure_ascii=False,
            ),
            "{supporting_context}": json.dumps(
                bundle.supporting_context,
                ensure_ascii=False,
            ),
            "{few_shot_examples}": json.dumps(
                DEFAULT_FEW_SHOT_ANSWER_EXAMPLES,
                ensure_ascii=False,
            ),
        }
        prompt = USER_PROMPT_TEMPLATE_ANSWER_REGEN
        for placeholder, value in replacements.items():
            prompt = prompt.replace(placeholder, value)
        return prompt

    def _build_regenerated_row(
        self,
        source_row: dict[str, object],
        response: dict[str, object],
        bundle: ArticleContextBundle,
        article: dict[str, object],
        attempt: int,
    ) -> dict[str, object]:
        """Chuyển output LLM thành row QA V2 đã hậu xử lý.

        Args:
            source_row: Row nguồn cần giữ metadata.
            response: JSON object LLM trả về.
            bundle: Context bundle của Article.
            article: Article gốc trong context.
            attempt: Số attempt ghi vào row.

        Returns:
            dict[str, object]: Row mới trước khi validate lại.
        """
        answer, used_candidate_ids, unresolved_facts = _parse_answer_response(
            response=response
        )
        raw_item = RawQAItemV2(
            question=str(source_row.get("question", "")),
            answer=answer,
            variant_type=VariantType(str(source_row.get("variant_type", ""))),
            reasoning_type=ReasoningType(str(source_row.get("reasoning_type", ""))),
            scenario_group_id=str(source_row.get("scenario_group_id", "")),
            used_candidate_ids=used_candidate_ids,
            unresolved_facts=unresolved_facts,
        )
        processed = post_process_item(
            raw_item=raw_item,
            candidates=bundle.candidates,
            article=article,
            qa_id=str(source_row.get("id", "")),
            attempt=attempt,
            supporting_context=bundle.supporting_context,
        )
        processed_data = processed.model_dump(mode="json")
        new_row = deepcopy(source_row)
        for key in (
            "answer",
            "unresolved_facts",
            "relevant_documents",
            "relevant_laws",
            "status",
            "status_reasons",
            "attempt",
        ):
            new_row[key] = processed_data[key]
        QAItemV2.model_validate(new_row)
        return new_row

    def _replace_row(
        self,
        rows: list[dict[str, object]],
        row_id: str,
        new_row: dict[str, object],
    ) -> list[dict[str, object]]:
        """Thay một row trong danh sách theo id.

        Args:
            rows: Danh sách row hiện tại.
            row_id: Row id cần thay.
            new_row: Row mới.

        Returns:
            list[dict[str, object]]: Danh sách row sau khi thay.
        """
        updated: list[dict[str, object]] = []
        found = False
        for row in rows:
            if str(row.get("id", "")) == row_id:
                updated.append(new_row)
                found = True
            else:
                updated.append(row)
        if not found:
            updated.append(new_row)
        return updated

    def _find_row(
        self,
        rows: list[dict[str, object]],
        row_id: str,
    ) -> Optional[dict[str, object]]:
        """Tìm row theo id.

        Args:
            rows: Danh sách row.
            row_id: Row id cần tìm.

        Returns:
            Optional[dict[str, object]]: Row tìm thấy hoặc None.
        """
        for row in rows:
            if str(row.get("id", "")) == row_id:
                return row
        return None

    def _is_checkpoint_done(
        self,
        checkpoint: dict[str, object],
        row_id: str,
    ) -> bool:
        """Kiểm tra row đã được đánh dấu xong trong checkpoint.

        Args:
            checkpoint: Dữ liệu checkpoint.
            row_id: Row id cần kiểm tra.

        Returns:
            bool: True nếu row đã xử lý xong.
        """
        rows = checkpoint.get("rows")
        if not isinstance(rows, dict):
            return False
        state = rows.get(row_id)
        return isinstance(state, dict) and state.get("status") == "done"

    def _mark_checkpoint_done(
        self,
        checkpoint: dict[str, object],
        row_id: str,
        status: str,
    ) -> None:
        """Đánh dấu một row đã xử lý xong trong checkpoint.

        Args:
            checkpoint: Dữ liệu checkpoint (bị cập nhật).
            row_id: Row id đã xử lý.
            status: Status của row sau xử lý.
        """
        rows = checkpoint.get("rows")
        if not isinstance(rows, dict):
            rows = {}
            checkpoint["rows"] = rows
        rows[row_id] = {
            "status": "done",
            "final_status": status,
            "updated_at": _now_iso(),
        }

    def _save_rows(self, rows: list[dict[str, object]]) -> None:
        """Ghi rows ra JSONL và bản JSON để dễ xem.

        Args:
            rows: Danh sách row cần ghi.
        """
        FileUtil.save_jsonl_file(
            data=rows,
            dir=self.output_dir,
            file_name=SCENARIO_FILE,
        )
        FileUtil.save_json_file(
            data=rows,
            dir=self.output_dir,
            file_name=SCENARIO_JSON_FILE,
        )

    def _save_checkpoint(self, checkpoint: dict[str, object]) -> None:
        """Ghi checkpoint regen ra file JSON.

        Args:
            checkpoint: Dữ liệu checkpoint.
        """
        checkpoint["updated_at"] = _now_iso()
        FileUtil.save_json_object(
            data=checkpoint,
            dir=self.output_dir,
            file_name=REGEN_CHECKPOINT_FILE,
        )

    def _build_final_rows(
        self,
        source_rows: list[dict[str, object]],
        output_rows: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        """Dựng danh sách row cuối theo đúng thứ tự nguồn.

        Args:
            source_rows: Danh sách row nguồn.
            output_rows: Danh sách row làm việc.

        Returns:
            list[dict[str, object]]: Danh sách row cuối.
        """
        output_map = {str(row.get("id", "")): row for row in output_rows}
        return [
            output_map.get(str(source_row.get("id", "")), deepcopy(source_row))
            for source_row in source_rows
        ]

    def _apply_validation_statuses(
        self,
        rows: list[dict[str, object]],
        validation_report: dict[str, object],
    ) -> list[dict[str, object]]:
        """Ghi status/status_reasons cuối từ validation report vào row.

        Args:
            rows: Danh sách row.
            validation_report: Report từ validate_rows.

        Returns:
            list[dict[str, object]]: Danh sách row đã cập nhật.
        """
        row_statuses = validation_report.get("row_statuses")
        status_map = row_statuses if isinstance(row_statuses, dict) else {}
        updated: list[dict[str, object]] = []
        for row in rows:
            row_id = str(row.get("id", ""))
            status_info = status_map.get(row_id)
            if isinstance(status_info, dict):
                row = deepcopy(row)
                row["status"] = status_info.get("status", row.get("status"))
                row["status_reasons"] = status_info.get(
                    "status_reasons",
                    row.get("status_reasons", []),
                )
            updated.append(row)
        return updated

    def _save_manifest(
        self,
        rows: list[dict[str, object]],
        validation_report: dict[str, object],
    ) -> None:
        """Ghi manifest output regen với counts mới.

        Args:
            rows: Danh sách row cuối.
            validation_report: Report từ validate_rows.
        """
        source_manifest_path = self.source_dir / MANIFEST_FILE
        manifest: dict[str, object] = {}
        if source_manifest_path.exists():
            loaded = FileUtil.load_json_file(file_path=source_manifest_path)
            if isinstance(loaded, dict):
                manifest = deepcopy(loaded)
        counts = validation_report.get("counts")
        counts_dict = counts if isinstance(counts, dict) else {}
        article_ids = {
            str(row.get("article_id", "")) for row in rows if row.get("article_id")
        }
        manifest.update(
            {
                "contract": "GENERATED_QA_V2",
                "schema_version": "2.1",
                "qa_type": "scenario",
                "prompt_version": ANSWER_PROMPT_VERSION,
                "context_file": str(self.context_file),
                "generated_at": _now_iso(),
                "counts": {
                    "total": len(rows),
                    "articles": len(article_ids),
                    "by_status": validation_report.get("status_counts", {}),
                    "by_variant_type": counts_dict.get("by_variant_type", {}),
                    "by_reasoning_type": counts_dict.get("by_reasoning_type", {}),
                },
            }
        )
        FileUtil.save_json_object(
            data=manifest,
            dir=self.output_dir,
            file_name=MANIFEST_FILE,
        )


def _parse_answer_response(
    response: dict[str, object],
) -> tuple[str, list[int], list[str]]:
    """Kiểm tra và parse JSON output answer regen.

    Args:
        response: JSON object LLM trả về.

    Returns:
        tuple[str, list[int], list[str]]: Answer, used_candidate_ids, unresolved_facts.

    Raises:
        CustomException: Khi response sai cấu trúc.
    """
    if not isinstance(response, dict):
        raise CustomException(
            message="LLM response phải là JSON object.",
            status_code=502,
            error_code="INVALID_ANSWER_REGEN_RESPONSE",
        )
    expected_keys = {"answer", "used_candidate_ids", "unresolved_facts"}
    if set(response) != expected_keys:
        raise CustomException(
            message=(
                "LLM response phải có đúng 3 field answer, "
                f"used_candidate_ids, unresolved_facts; nhận được {sorted(response)}."
            ),
            status_code=502,
            error_code="INVALID_ANSWER_REGEN_RESPONSE",
        )
    answer = response.get("answer")
    used_candidate_ids = response.get("used_candidate_ids")
    unresolved_facts = response.get("unresolved_facts")
    if not isinstance(answer, str) or not answer.strip():
        raise CustomException(
            message="answer phải là chuỗi khác rỗng.",
            status_code=502,
            error_code="INVALID_ANSWER_REGEN_RESPONSE",
        )
    if not isinstance(used_candidate_ids, list) or any(
        not isinstance(item, int) or isinstance(item, bool)
        for item in used_candidate_ids
    ):
        raise CustomException(
            message="used_candidate_ids phải là danh sách số nguyên.",
            status_code=502,
            error_code="INVALID_ANSWER_REGEN_RESPONSE",
        )
    if not isinstance(unresolved_facts, list) or any(
        not isinstance(item, str) for item in unresolved_facts
    ):
        raise CustomException(
            message="unresolved_facts phải là danh sách chuỗi.",
            status_code=502,
            error_code="INVALID_ANSWER_REGEN_RESPONSE",
        )
    return answer.strip(), list(used_candidate_ids), list(unresolved_facts)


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


def _status_rank(status: str) -> int:
    """Quy đổi status thành thứ hạng so sánh.

    Args:
        status: Giá trị ok | warning | failed.

    Returns:
        int: ok=0, warning=1, failed=2.
    """
    if status == ItemStatus.OK.value:
        return 0
    if status == ItemStatus.WARNING.value:
        return 1
    return 2


def _count_reason_level(reasons: object, level: str) -> int:
    """Đếm số reason theo level.

    Args:
        reasons: Danh sách reason.
        level: Level cần đếm.

    Returns:
        int: Số reason phù hợp.
    """
    if not isinstance(reasons, list):
        return 0
    return sum(
        1
        for reason in reasons
        if isinstance(reason, dict) and reason.get("level") == level
    )


def _count_statuses(rows: list[dict[str, object]]) -> dict[str, int]:
    """Đếm số row theo status.

    Args:
        rows: Danh sách row.

    Returns:
        dict[str, int]: Số lượng theo status.
    """
    counts = {"ok": 0, "warning": 0, "failed": 0}
    for row in rows:
        status = str(row.get("status", "failed"))
        counts[status] = counts.get(status, 0) + 1
    return counts


def _count_values(
    rows: list[dict[str, object]],
    key: str,
) -> dict[str, int]:
    """Đếm số row theo giá trị của một field.

    Args:
        rows: Danh sách row.
        key: Tên field cần đếm.

    Returns:
        dict[str, int]: Số lượng theo giá trị field.
    """
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key, ""))
        counts[value] = counts.get(value, 0) + 1
    return counts


def _now_iso() -> str:
    """Trả về thời gian UTC hiện tại dạng ISO.

    Returns:
        str: Thời gian ISO UTC.
    """
    return datetime.now(timezone.utc).isoformat()
