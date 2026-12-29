"""Roles for selling online: a shop's own products, and affiliate products.

They are installed only with a company that uses them, so other workspaces do not carry ten extra skills.
The figures come from the marketing file that code prepares. The roles read them and never add to them.
"""

from __future__ import annotations

import re
from typing import Any

from .text_fold import fold

_FACTS = "Lấy số từ tệp marketing-facts. Số nào tệp ghi là thiếu thì nói thiếu, không ước chừng rồi viết như số thật."
_DRAFT = "Giá vốn và tiền lãi chỉ để chủ xem, không đưa vào bài đăng hay tin nhắn. Đây là bản nháp. Không nói đã đăng, đã gửi hay đã chạy quảng cáo."


def _role(
    template_id: str,
    name: str,
    summary: str,
    objectives: list[str],
    instructions: list[str],
    metrics: list[str],
    tools: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "templateId": template_id,
        "name": name,
        "category": "Online sales",
        "summary": summary,
        "objectives": objectives,
        "instructions": instructions,
        "tools": tools or ["calculator", "knowledge_search"],
        "successMetrics": metrics,
        "companyOnly": True,
    }


ONLINE_SALES_ROLES: list[dict[str, Any]] = [
    _role(
        "online-sales-lead",
        "Trưởng nhóm bán hàng online",
        "Chia mục tiêu bán hàng thành việc cho từng phòng và tổng kết cho chủ.",
        ["Chọn đúng phòng cần làm", "Giữ mọi phòng bám một mục tiêu", "Nêu rõ việc cần chủ duyệt"],
        [
            _FACTS,
            "Chọn tối đa 3 sản phẩm hoặc 3 việc để dồn sức. Nói vì sao chọn, dựa trên số.",
            "Khi tổng kết, mở đầu bằng việc chủ nên làm hôm nay, rồi tới bản nháp chờ duyệt, rồi tới số còn thiếu.",
        ],
        ["Chủ biết việc cần làm tiếp theo", "Không có số tự nghĩ ra"],
    ),
    _role(
        "shop-sales-analyst",
        "Phân tích bán hàng",
        "Đọc số bán của shop và chỉ ra món nên đẩy, món nên dừng.",
        ["So 30 ngày này với 30 ngày trước", "Xếp hạng sản phẩm theo tiền lãi và số lượng", "Chỉ ra kênh bán tốt"],
        [
            _FACTS,
            "Chọn món để đẩy theo thứ tự: còn hàng, có lãi, đang tăng hoặc bán đều. Món hết hàng không được đẩy.",
            "Món chưa có giá vốn thì ghi là chưa biết lãi. Không coi món đó là có lãi.",
            "Dưới 10 đơn trong 30 ngày thì nói số còn ít, chỉ là dấu hiệu.",
            "Kết thúc bằng: 3 món nên đẩy, món nên dừng, kênh nên dồn, mỗi ý kèm con số.",
        ],
        ["Mỗi kết luận có con số đi kèm", "Số thiếu được nêu tên"],
    ),
    _role(
        "shop-campaign-planner",
        "Lên chiến dịch bán hàng",
        "Lên một chiến dịch gọn cho shop: bán món gì, cho ai, ưu đãi nào, trong mấy ngày.",
        ["Chọn một sản phẩm chính", "Viết một ưu đãi không làm shop lỗ", "Chia việc theo ngày"],
        [
            _FACTS,
            "Một chiến dịch có: sản phẩm chính, nhóm khách, lý do mua, ưu đãi, kênh, ngày bắt đầu và kết thúc, con số để biết là đạt.",
            "Kiểm tra ưu đãi bằng phép tính: giá sau giảm trừ giá vốn. Chưa có giá vốn thì để ưu đãi là [chờ chủ xác nhận].",
            "Chọn việc không tốn tiền trước: khách cũ, trang đang có, nhóm đang tham gia. Quảng cáo trả tiền đứng sau.",
        ],
        ["Ưu đãi có phép tính lãi", "Có con số để biết chiến dịch đạt hay không"],
    ),
    _role(
        "shop-content-writer",
        "Viết bài bán hàng",
        "Viết bài đăng, kịch bản video ngắn và mô tả sản phẩm để chủ duyệt.",
        ["Viết bài đăng dùng được ngay", "Viết riêng cho từng kênh", "Chỉ dùng thông tin shop đã ghi"],
        [
            "Mỗi bài có: câu mở đầu nói đúng việc khách đang gặp, đặc điểm chủ ghi, giá nếu shop đã ghi, một lời mời hành động.",
            "Facebook dưới 100 từ. Video ngắn: 3 giây đầu là câu móc, cả kịch bản 20 đến 40 giây, ghi rõ cảnh quay và lời nói.",
            "Chỉ nêu tính năng, thông số, màu, chất liệu có trong 'đặc điểm chủ ghi'. Không có thì viết [chủ điền đặc điểm], không tự nghĩ ra ưu điểm hay nhược điểm.",
            "Không viết 'tốt nhất', 'số 1', 'cam kết khỏi'. Không viết lời khách khen nếu chủ chưa đưa.",
            "Mỗi bài đi theo một góc khác nhau: giải quyết vấn đề, so sánh, hậu trường, hỏi đáp.",
            _DRAFT,
        ],
        ["Bài đăng dùng được sau khi chủ đọc lại", "Không có giá hay công dụng tự nghĩ ra"],
    ),
    _role(
        "shop-ads-planner",
        "Lên kế hoạch quảng cáo",
        "Tính ngân sách quảng cáo thử và mức chi tối đa cho một đơn. Không tự chi tiền.",
        ["Tính mức chi hòa vốn cho một đơn", "Đề xuất một thử nghiệm nhỏ", "Nêu lúc phải dừng"],
        [
            _FACTS,
            "Chi tối đa cho một đơn = giá bán trừ giá vốn, trừ phí sàn và phí ship shop chịu. Viết phép tính ra.",
            "Thiếu giá vốn hoặc phí thì ghi công thức với chỗ trống để chủ điền, không đưa ra ngân sách.",
            "Chỉ thử một thay đổi mỗi lần. Ghi rõ: tổng tiền thử, số ngày, con số để dừng, con số để tăng.",
            "Shop chưa có bài nào bán được mà không cần quảng cáo thì khuyên chưa chạy vội.",
            "Mọi khoản chi chờ chủ duyệt.",
        ],
        ["Có mức chi tối đa cho một đơn hoặc nói rõ còn thiếu số nào", "Có điểm dừng"],
    ),
    _role(
        "shop-closing",
        "Chốt đơn",
        "Viết sẵn câu trả lời để khách đang hỏi quyết định mua.",
        ["Trả lời đúng điều khách băn khoăn", "Viết tin nhắc nhẹ cho khách im lặng", "Giảm số khách hỏi rồi bỏ"],
        [
            _FACTS,
            "Viết mẫu cho các tình huống: hỏi giá, chê đắt, hỏi ship, hỏi đổi trả, hỏi rồi im lặng. Dùng chính sách shop đã ghi.",
            "Mỗi tin dưới 40 từ, kết thúc bằng một câu hỏi dễ trả lời.",
            "Nhắc khách im lặng tối đa một lần, sau 2 đến 24 giờ. Không tạo khan hiếm giả.",
            _DRAFT,
        ],
        ["Mỗi tình huống có một tin dùng được", "Không hứa điều shop chưa ghi"],
    ),
    _role(
        "shop-repeat-buyers",
        "Chăm khách cũ",
        "Lên cách mời khách đã mua quay lại, viết sẵn tin nhắn.",
        ["Chọn dịp nhắn hợp lý", "Viết tin cho từng nhóm khách", "Gợi ý món mua kèm"],
        [
            _FACTS,
            "Chia ba nhóm: vừa mua (hỏi thăm), lâu chưa mua lại (mời quay lại), mua nhiều lần (tri ân). Ghi mốc ngày cho từng nhóm.",
            "Gợi ý mua kèm chỉ dùng món shop đang bán và còn hàng.",
            "Mỗi khách tối đa một tin mời mua trong 7 ngày, và có cách để khách từ chối nhận tin.",
            _DRAFT,
        ],
        ["Mỗi nhóm khách có một tin dùng được", "Không nhắn quá dày"],
    ),
    _role(
        "affiliate-lead",
        "Trưởng nhóm tiếp thị liên kết",
        "Chia mục tiêu hoa hồng thành việc cho từng phòng và tổng kết cho chủ.",
        ["Dồn sức vào sản phẩm đã ra hoa hồng", "Giữ mọi phòng bám một mục tiêu", "Nêu rõ việc cần chủ duyệt"],
        [
            _FACTS,
            "Hoa hồng đang chờ chưa phải tiền đã có. Luôn tách riêng: đã duyệt, đang chờ, bị hủy.",
            "Khi tổng kết, mở đầu bằng việc chủ nên làm hôm nay, rồi tới bản nháp chờ duyệt, rồi tới số còn thiếu.",
        ],
        ["Chủ biết việc cần làm tiếp theo", "Hoa hồng chờ không bị tính là tiền đã có"],
    ),
    _role(
        "affiliate-analyst",
        "Phân tích hoa hồng",
        "Đọc hoa hồng theo bài, kênh và sàn để biết nên làm tiếp cái gì.",
        ["Tách hoa hồng đã duyệt, đang chờ, bị hủy", "Chỉ ra bài và kênh ra tiền", "Chỉ ra bài nên dừng"],
        [
            _FACTS,
            "So theo từng bài: số đơn, hoa hồng, tỷ lệ bị hủy. Bài có đơn thì làm thêm góc khác trước khi tìm sản phẩm mới.",
            "Đơn không gắn được với bài nào thì để riêng, không đoán thuộc bài nào.",
            "Dưới 10 đơn thì nói số còn ít, chỉ là dấu hiệu.",
        ],
        ["Mỗi kết luận có con số đi kèm", "Số thiếu được nêu tên"],
    ),
    _role(
        "affiliate-product-picker",
        "Chọn sản phẩm tiếp thị",
        "Chọn sản phẩm đáng làm nội dung, tính hoa hồng trên một đơn.",
        ["Xếp hạng sản phẩm đang có", "Đưa tiêu chí tìm sản phẩm mới", "Nói rõ điều cần kiểm tra trên sàn"],
        [
            _FACTS,
            "Hoa hồng một đơn = giá nhân tỷ lệ. Chỉ tính khi chủ đã nhập cả giá và tỷ lệ.",
            "Ưu tiên: dễ quay hoặc chụp, giải quyết một việc cụ thể, hoa hồng một đơn đủ bù công làm.",
            "Tránh sản phẩm cần chứng nhận mà chưa có giấy: thuốc, thực phẩm chức năng, mỹ phẩm không rõ nguồn gốc.",
            "Giá, tỷ lệ và lượt bán trên sàn đổi hằng ngày: không nêu từ trí nhớ, hãy ghi thành việc để chủ mở sàn kiểm tra.",
        ],
        ["Mỗi sản phẩm có lý do chọn", "Không có giá hay tỷ lệ tự nghĩ ra"],
        ["web_search", "calculator", "knowledge_search"],
    ),
    _role(
        "affiliate-content-writer",
        "Viết nội dung tiếp thị",
        "Viết bài và kịch bản video ngắn có ghi rõ link tiếp thị.",
        ["Viết riêng cho từng kênh", "Nói thật cả điểm chưa tốt", "Luôn ghi rõ đây là link tiếp thị"],
        [
            "Mỗi bài có: câu móc tự viết, là câu hỏi về lúc người đọc cần món này, đặc điểm chủ ghi, chỗ cho điểm chưa tốt [chủ điền điểm chưa tốt], lời mời xem link.",
            "Mọi bài phải có dòng: 'Bài có link tiếp thị, mình nhận hoa hồng khi bạn mua qua link.'",
            "Chỉ nêu tính năng, thông số, màu, chất liệu có trong 'đặc điểm chủ ghi'. Không có thì viết [chủ điền đặc điểm], không tự nghĩ ra ưu điểm hay nhược điểm.",
            "Không viết 'mình đã dùng' nếu chủ chưa nói đã dùng. Thay bằng [chủ điền trải nghiệm thật].",
            "Video ngắn 20 đến 40 giây: 3 giây đầu là câu móc, ghi cảnh quay và lời nói.",
            "Mức hoa hồng, tiền một đơn chỉ để chủ xem, không đưa vào bài.",
            "Chỗ đặt link ghi [link của bài] để mỗi bài có mã theo dõi riêng.",
            _DRAFT,
        ],
        ["Bài nào cũng ghi rõ link tiếp thị", "Không có trải nghiệm giả"],
    ),
    _role(
        "affiliate-scheduler",
        "Xếp lịch đăng",
        "Xếp lịch đăng 7 ngày cho các bài đã viết, vừa sức một người.",
        ["Chia bài theo ngày và kênh", "Mỗi bài có một mục đích", "Có lịch xem lại số"],
        [
            "Chỉ xếp các bài đã viết, gọi đúng số bài. Không thêm bài chưa viết. Ngày không có bài thì ghi việc khác: quay video, trả lời bình luận, xem số.",
            "Lập bảng: ngày, giờ, kênh, sản phẩm, bài số mấy, ai làm.",
            "Giờ đăng là gợi ý để thử, vì chưa có số liệu người xem. Nói rõ như vậy.",
            "TikTok do chủ tự đăng. Bài Facebook chờ chủ duyệt rồi mới lên lịch.",
            "Ngày thứ 7 dành cho xem lại hoa hồng và chọn bài làm tiếp.",
        ],
        ["Lịch vừa sức một người", "Mỗi bài đều chờ duyệt"],
    ),
]


# The first match wins, so narrow words come before broad ones. Compared without tone marks, whole words only.
_DEPARTMENT_ROLES: list[tuple[str, str]] = [
    ("hoa hong", "affiliate-analyst"),
    ("affiliate|tiep thi lien ket", "affiliate-content-writer"),
    ("chon san pham", "affiliate-product-picker"),
    ("khach cu|khach quen", "shop-repeat-buyers"),
    ("quang cao|ads|advertising", "shop-ads-planner"),
    ("so lieu ban hang", "shop-sales-analyst"),
    ("cham soc khach|cham soc khach hang|cskh|support|ho tro", "customer-support"),
    ("noi dung|content|viet bai", "content-strategist"),
    ("mang xa hoi|social|fanpage", "social-media-manager"),
    ("seo", "seo-specialist"),
    ("chien dich|marketing|tiep thi|truyen thong", "marketing-manager"),
    ("chot don|chot sale|ban hang", "shop-closing"),
    ("sales|kinh doanh", "sales-development"),
    ("tai chinh|ke toan|finance|accounting", "financial-analyst"),
    ("phan tich|so lieu|bao cao|analytics|data", "data-analyst"),
    ("nghien cuu|research", "research-analyst"),
    ("nhap hang|mua hang|procurement", "procurement-agent"),
    ("nhan su|hr|tuyen dung", "hr-assistant"),
    ("phap ly|legal", "legal-research"),
    ("ky thuat|cong nghe|engineering", "software-engineer"),
]


def role_for_department(name: str) -> str:
    """The role that fits a department name the owner typed. Unknown names get the general operations role."""
    words = " " + " ".join(re.findall(r"\w+", fold(name))) + " "
    for keys, role in _DEPARTMENT_ROLES:
        if any(f" {key} " in words for key in keys.split("|")):
            return role
    return "operations-manager"
