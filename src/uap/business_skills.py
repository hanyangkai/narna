"""Working methods for the jobs an owner, a small business, or a company does every week.

Each one names its inputs, the steps, who approves, and what to do when something is missing.
They use the shop figures, files, and tools NARNA already has. Rates set by law change, so a
method says to look the rate up instead of stating it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .agent_skills import SkillStore
from .text_fold import fold

TAGS = ["business", "operating"]

_SHARED = (
    "\nCách làm chung: chỉ dùng số có trong file đính kèm, số liệu shop, hoặc kết quả công cụ của lượt này. "
    "Thiếu số nào thì ghi \"chưa có\" và nêu tên số đó, không ước lượng thay. "
    "Bước ghi (người) là việc của người: chuẩn bị sẵn rồi dừng ở đó, không nói là đã làm. "
    "Không thêm quyền lợi, cam kết, chính sách, ngày giờ hay điều kiện mà chủ chưa nói. "
    "Người hỏi chỉ nhờ đọc hoặc hỏi một con số thì trả lời thẳng, không làm file."
)

# id, department, name, when to use, body, tools, words that call it.
# Words are compared without tone marks. {n} stands for a space, or up to n words in between.
_SPECS: tuple[tuple[str, str, str, str, str, tuple[str, ...], str], ...] = (
    (
        "biz-ban-tin-sang", "Điều hành", "Bản tin sáng cho chủ",
        "Chủ hỏi hôm nay có gì cần làm, hoặc muốn tóm tắt tình hình shop.",
        "Kết quả: một tin đọc trong 1 phút.\n"
        "1. Lấy đơn và doanh thu trong số liệu shop. Số liệu này là tổng 30 ngày, nên không gọi đó là số của hôm qua.\n"
        "2. Xem việc đang mở, việc trễ hạn, lịch hẹn và email mới nếu đã kết nối.\n"
        "3. Tìm việc có thể mất tiền hôm nay: khách chờ lâu, đơn kẹt, nợ đến hạn, hàng sắp hết.\n"
        "4. Chọn tối đa 3 việc cần chủ quyết. Mỗi việc một dòng: chuyện gì, mất gì nếu để đó, đề xuất.\n"
        "5. Soạn sẵn bản nháp cho việc đầu tiên.\n"
        "6. Dòng cuối ghi nguồn nào chưa kết nối. Nếu chủ muốn nhận mỗi sáng, đề nghị đặt lịch chạy tự động.",
        ("task_list", "calendar_list", "gmail_search", "social_inbox_read"),
        r"ban tin{2}sang|tom tat{2}(?:tinh hinh|hom qua|shop)|(?:hom nay|sang nay|bua nay){4}(?:co gi|viec gi|can lam gi|lam gi|gap)|"
        r"(?:tinh hinh|bao cao){2}(?:shop|cua hang|kinh doanh){1}(?:hom qua|hom nay|sang nay)|viec{1}(?:gap|quan trong){2}hom nay|(?:daily|morning) (?:brief\w*|report)|"
        r"(?:hom nay|hom qua|sang nay){1}(?:shop|cua hang|quan|tiem|cong ty){3}(?:the nao|ra sao|sao roi|co gi)|(?:shop|cua hang|quan|tiem|cong ty){3}(?:hom nay|hom qua){2}(?:the nao|ra sao|sao roi|co gi)|tinh hinh (?:shop|cua hang|quan|tiem)|"
        r"(?:bao cao|bao){2}nhanh{6}(?:hom qua|hom nay|sang)|hom qua ban{2}(?:duoc|bao nhieu)|"
        r"viec{1}can lam{1}hom nay",
    ),
    (
        "biz-gia-von-lai", "Tài chính", "Giá vốn và lãi từng món",
        "Muốn biết mỗi món lời bao nhiêu sau mọi chi phí, hoặc món nào đang lỗ.",
        "Đầu vào: giá bán, giá nhập, đóng gói, phí sàn, phí thanh toán, phí giao shop chịu, tỷ lệ hoàn, quảng cáo.\n"
        "1. Hỏi hoặc để trống khoản còn thiếu. Phí sàn thay đổi, nên tra mức hiện hành và ghi nguồn.\n"
        "2. Cộng mọi chi phí cho một món. Phí chung như quảng cáo thì ghi rõ cách chia.\n"
        "3. Lãi một món = giá bán trừ tổng chi phí. Tỷ lệ lãi = lãi chia giá bán.\n"
        "4. Lập bảng: món, giá bán, từng chi phí, lãi, tỷ lệ. Xếp món lỗ lên đầu.\n"
        "5. Với món lỗ hoặc lời mỏng, đưa 3 mức giá và số cần bán ở mỗi mức.\n"
        "6. Có từ 3 món trở lên thì làm file Excel có công thức sống.\n"
        "7. Chủ chọn giá mới (người).",
        ("calculator", "file_create", "web_search"),
        r"gia von|(?:lai|loi){3}(?:tung|moi|mot|1) (?:mon|san pham|cai|don|ma)|(?:mon|san pham|mat hang|ma hang){1}nao{4}(?:lo|lai|loi)\b|"
        r"(?:con|duoc|thi){2}(?:lai|loi){2}bao nhieu|(?:lai|loi){2}bao nhieu{4}(?:phi|tru)|ban{3}(?:bi|dang) lo|tru{2}phi (?:san|shopee|tiktok|lazada)|(?:profit|margin) per (?:item|product|unit)|cost of goods|"
        r"(?:ban|gia){4}\d+\s?(?:k|nghin|ngan|tr|trieu|dong|d){3}(?:lai|loi|lo)\b|\d+\s?(?:k|nghin|ngan|tr|trieu){3}(?:co|con|duoc){1}(?:lai|loi)|ban{3}(?:co|con) (?:lai|loi)|"
        r"(?:nhap|von){1}\d+\s?\w*{2}ban{1}\d+|co (?:lai|loi) (?:khong|ko|k)\b",
    ),
    (
        "biz-doi-tra", "Chăm sóc khách hàng", "Đổi, trả, hoàn tiền",
        "Khách xin đổi hàng, trả hàng hoặc hoàn tiền.",
        "Đầu vào: đơn, ngày nhận, ảnh lỗi, chính sách đổi trả của shop.\n"
        "1. Tìm chính sách đổi trả trong thông tin shop. Chưa có thì nói rõ, và không hứa thay chủ.\n"
        "2. Phân loại: lỗi shop, lỗi giao hàng, hay khách đổi ý.\n"
        "3. Đưa 2 đến 3 cách xử lý (đổi, hoàn, bù) kèm chi phí shop chịu ở mỗi cách, rồi chọn một cách.\n"
        "4. Viết một tin trả lời khách, dưới 80 từ: nhận lỗi đúng chỗ, xin ảnh nếu chưa có, bước kế tiếp và khi nào.\n"
        "5. Chủ duyệt cách xử lý và mức tiền (người).\n"
        "6. Liệt kê việc sau khi duyệt: vận đơn thu hồi, kiểm hàng về, nhập kho, chủ chuyển tiền hoàn (người).\n"
        "7. Ghi lý do trả để cuối tháng biết lỗi nào lặp lại.",
        ("social_reply", "knowledge_search", "task_create"),
        r"(?:doi|hoan) tra|hoan{1}tien|(?:gui|muon|doi|xin|bi){2}tra{1}hang|(?:muon|doi|xin){2}(?:gui )?tra lai|(?:doi|xin|muon) doi (?:hang|size|mau|san pham|cai)|refund|return (?:an? )?(?:item|order|product)|"
        r"(?:doi|muon doi|xin doi){1}size|(?:mac|mang|di){1}(?:khong|ko|k|bi) (?:vua|chat|rong)|khach{4}doi{1}(?:hang|size|mau|cai khac)|(?:tra|doi) (?:do|ao|quan|vay|giay)|"
        r"(?:doi|xin|muon){1}(?:lay )?lai tien|(?:khong|ko|k) (?:giong|dung) (?:hinh|anh|mo ta|mau)",
    ),
    (
        "biz-khieu-nai", "Chăm sóc khách hàng", "Khiếu nại nặng",
        "Khách rất giận, dọa đăng bài, hoặc sản phẩm gây hại.",
        "1. Chấm mức nặng: an toàn sức khỏe, tiền, uy tín. Có người bị thương hay dị ứng thì việc đầu tiên là khuyên khách ngừng dùng và đi khám nếu cần.\n"
        "2. Tóm tắt sự việc theo giờ từ lời kể và tin nhắn có thật. Tách điều đã rõ và điều chưa rõ.\n"
        "3. Nói ai phải biết ngay. Có thương tích, đòi bồi thường lớn hoặc nhắc tới kiện thì đề nghị gọi luật sư trước khi trả lời về trách nhiệm.\n"
        "4. Soạn lời nhắn đầu tiên, dưới 80 từ: xin lỗi về trải nghiệm, nói bước kế tiếp và giờ liên hệ. Không đổ lỗi, không nhận trách nhiệm pháp lý, không đòi khách gỡ bài.\n"
        "5. Đưa 2 phương án bù với chi phí. Chủ chọn (người).\n"
        "6. Người có quyền gọi khách (người). Soạn sẵn 5 ý để nói.\n"
        "7. Ngừng gửi tin quảng cáo cho khách này cho tới khi xong.\n"
        "8. Khi xong, ghi nguyên nhân gốc và một việc để lỗi không lặp lại.",
        ("social_inbox_read", "social_reply", "task_create"),
        r"khieu nai|boc phot|(?:doa|dang bai){3}(?:kien|boc|to cao|len mang|facebook)|khach{6}(?:tuc gian|noi gian|gian du|di ung|ngo doc|bi thuong|chui)|(?:di ung|ngo doc|bong|bi thuong){4}(?:khach|san pham)|angry customer|customer complaint|"
        r"(?:lua dao|treo dau de|boc|bao cong an|kien){4}(?:shop|minh|em|len)|khach{3}(?:chui|mang|lam lon|lam am|noi nong|doa)|(?:dang|dua) len (?:nhom|group|mang|facebook|fb)|danh gia 1 sao|"
        r"doi (?:boi thuong|den bu)|(?:an|uong|dung|xai|boi){4}(?:dau bung|non|noi man|ngua|sung|nhap vien)",
    ),
    (
        "biz-don-ket", "Vận hành", "Đơn kẹt và hoàn",
        "Đơn đứng yên, giao hỏng, khách không nhận, hoặc hàng hoàn nhiều.",
        "Đầu vào: mã vận đơn, ngày gửi, trạng thái cuối, lý do hỏng.\n"
        "1. Lập bảng đơn kẹt: mã, số ngày đứng yên, tiền thu hộ, lý do. Chưa có danh sách thì xin file từ bên giao.\n"
        "2. Chia theo lỗi: sai số hoặc địa chỉ, khách vắng, khách từ chối, thất lạc.\n"
        "3. Xếp theo tiền có thể mất.\n"
        "4. Soạn tin cho từng nhóm: hỏi lại địa chỉ, hẹn giờ giao mới, hoặc hỏi lý do không nhận.\n"
        "5. Soạn yêu cầu phát lại hoặc khiếu nại bồi thường gửi bên giao. Thời hạn khiếu nại của mỗi hãng khác nhau, nên tra trên trang của hãng.\n"
        "6. Chủ quyết gửi lại miễn phí hay bỏ đơn (người).\n"
        "7. Tính tỷ lệ hoàn theo nguồn khách và theo món, rồi đề xuất một thay đổi, ví dụ xin cọc với đơn lớn. Không chặn khách chỉ vì một lần hoàn.",
        ("social_reply", "web_search", "file_create", "task_create"),
        r"don{4}(?:ket|dung im|dung yen|khong di chuyen|giao hong|that lac|chua toi|chua den|giao that bai)|bom hang|boom hang|hang hoan|don hoan|ti le hoan|ty le hoan|(?:khong|ko|k) nhan hang|giao{1}(?:khong thanh cong|that bai)|(?:stuck|failed|lost) (?:order|deliver\w*|shipment)s?|"
        r"(?:khong|ko|k) (?:lien lac|goi|lien he){2}(?:nguoi nhan|khach)|(?:shipper|ben giao|giao hang|van chuyen|ghtk|ghn|viettel post|j&t){5}(?:khong|ko|k|cham|lau|tre)|don{3}(?:cham|lau|tre){2}(?:chua|khong|qua)|khach{2}(?:bom|boom|khong nhan|tu choi nhan)|(?:khach|don) (?:bi )?hoan|"
        r"(?:chua|khong) nhan duoc{1}(?:hang|don)|don{9}chua nhan duoc|khach chua nhan duoc|"
        r"(?:bao|bi) hoan{1}\d+ don",
    ),
    (
        "biz-chuan-bi-gap", "Bán hàng", "Chuẩn bị và ghi cuộc gặp",
        "Sắp gặp khách hoặc đối tác, hoặc vừa gặp xong và cần ghi lại.",
        "Trước khi gặp:\n"
        "1. Tóm tắt người gặp và công ty của họ trong 5 dòng, có link nguồn. Xem email và lịch cũ nếu đã kết nối.\n"
        "2. Nêu một mục tiêu cho cuộc gặp và 5 câu hỏi.\n"
        "3. Dự đoán 3 điều họ có thể ngại, kèm câu trả lời và bằng chứng của mình. Chưa có bằng chứng thì để trống.\n"
        "Sau khi gặp:\n"
        "4. Đổi ghi chú thành: họ cần gì, đã hứa gì, ai làm, ngày nào. Điều không có trong ghi chú thì không thêm.\n"
        "5. Tạo việc cho từng lời hứa có ngày.\n"
        "6. Soạn email cảm ơn, nhắc lại điều đã thống nhất. Người duyệt trước khi gửi (người).\n"
        "Ghi âm chỉ dùng khi mọi người tham gia đồng ý.",
        ("web_search", "calendar_list", "gmail_search", "task_create"),
        r"(?:chuan bi|sap|di|truoc khi|mai){4}(?:gap|hop voi|hop cung){1}(?:khach|doi tac|nha dau tu|ben|cong ty)|(?:vua|moi){2}(?:gap|hop){6}(?:xong|ghi|tom tat)|bien ban{1}(?:hop|cuoc hop|gap)|(?:ghi|tom tat){3}cuoc (?:hop|gap)|meeting (?:prep|notes|minutes)|prepare for (?:a|the|my) meeting|"
        r"(?:co hen|hen gap|di gap|sap gap|buoi hen|buoi gap|cuoc hen){4}(?:giam doc|khach|doi tac|sep|ben|chu|cong ty|nha dau tu)|(?:thuyet phuc|dam phan){3}(?:doi tac|khach lon|nha dau tu)|(?:hop|gap){3}xong|"
        r"trinh bay{2}(?:nha dau tu|khach|doi tac|ban giam doc)",
    ),
    (
        "biz-xem-hop-dong", "Pháp lý", "Xem hợp đồng nhận được",
        "Nhận hợp đồng từ bên khác và muốn biết rủi ro trước khi ký.",
        "Đây là việc đọc và nhận xét, không phải viết hợp đồng mới. Chưa có nội dung hợp đồng thì xin file.\n"
        "1. Tóm tắt trong 5 dòng: ai, làm gì, bao nhiêu tiền, trả khi nào, bao lâu.\n"
        "2. Tìm 3 rủi ro lớn nhất cho phía người hỏi. Mỗi rủi ro trích đúng điều khoản và số điều.\n"
        "3. Xem kỹ: phạt và bồi thường, tự gia hạn, chấm dứt sớm, tăng giá, cọc, độc quyền, quyền với dữ liệu và thương hiệu, nơi giải quyết tranh chấp.\n"
        "4. Chia đỏ (không nên ký như vậy), vàng (nên sửa), xanh (ổn).\n"
        "5. Với điểm đỏ và vàng, viết câu đề nghị sửa và một câu dự phòng nếu bên kia không chịu.\n"
        "6. Nêu điều hợp đồng không nhắc tới mà nên có.\n"
        "7. Điểm đỏ cần luật sư xem trước khi ký (người). Trang mờ hoặc thiếu thì nói rõ và không đoán.",
        ("knowledge_search", "file_create"),
        r"(?:xem|doc|ra soat|kiem tra|coi|review|check){6}hop dong{8}(?:nay|bat loi|rui ro|truoc khi ky|gi khong|on khong|duoc khong)|(?:ra soat|review|kiem tra|xem ho|xem giup|doc giup){4}hop dong|hop dong{6}(?:bat loi|rui ro|co gi|truoc khi ky|co on|co nen ky)|(?:review|check) (?:this|the|my|a) contract|"
        r"(?:soi|xem|doc|coi|ra soat){4}(?:dieu khoan|thoa thuan)|dieu khoan{5}(?:on khong|bat loi|rui ro|nguy hiem|thiet)|sap ky{5}(?:hop dong|dai ly|doi tac|nay)|co nen ky|"
        r"hop dong{5}(?:y chinh|nguy hiem|tom tat|giai thich)|(?:tom tat|tom|giai thich){4}hop dong",
    ),
    (
        "biz-quang-cao-dung-luat", "Pháp lý", "Kiểm tra nội dung trước khi đăng",
        "Muốn biết bài đăng, quảng cáo hoặc lời livestream có câu nào dễ vi phạm.",
        "Chưa có nội dung thì xin nội dung và loại hàng.\n"
        "1. Đánh dấu câu dễ sai: nhất, số một, duy nhất, chữa khỏi, cam kết kết quả, trước và sau, giảm giá không rõ thời hạn.\n"
        "2. Với mỗi câu, hỏi bằng chứng cần có. Không có thì thay câu.\n"
        "3. Hàng cần giấy xác nhận nội dung quảng cáo (thực phẩm chức năng, mỹ phẩm, thuốc, thiết bị y tế, dịch vụ khám chữa bệnh) thì báo ngay. Tra quy định hiện hành và ghi nguồn.\n"
        "4. Kiểm tra ảnh, nhạc, người trong hình có được đồng ý, và bài có phải ghi là được tài trợ.\n"
        "5. Trả bảng: câu gốc, vì sao dễ sai, câu thay. Rồi đưa bản đã sửa đầy đủ.\n"
        "6. Nói rõ đây là kiểm tra sơ bộ. Hàng ở bước 3 luôn cần người phụ trách pháp lý xem (người).",
        ("web_search", "web_fetch"),
        r"(?:bai|noi dung|quang cao|caption|livestream|content){6}(?:vi pham|dung luat|bi phat|sai luat|hop phap|bi khoa)|(?:kiem tra|xem|duyet|soat){4}(?:bai|noi dung|quang cao|caption){3}truoc khi dang|(?:ad|post|content) (?:compliance|legal check)|is this (?:ad|post) legal|"
        r"(?:viet|ghi|noi|dung chu){6}(?:co sao khong|co duoc khong|duoc khong|co bi phat|co bi khoa)|(?:tri|chua|khoi) (?:mun|benh|nam|khoi){5}(?:quang cao|bai|sao khong|duoc khong)|(?:bi|so) (?:facebook|tiktok|san) (?:khoa|phat|go)",
    ),
    (
        "biz-nghe-khach", "Sản phẩm", "Gom ý kiến khách",
        "Muốn biết khách hay khen chê gì để chọn việc cần sửa.",
        "Đầu vào: tin nhắn, đánh giá, lý do trả hàng, lý do không mua. Lấy từ hộp thư shop nếu đã kết nối, nếu không thì xin dán vào hoặc gửi file.\n"
        "1. Bỏ tên, số điện thoại và địa chỉ của khách.\n"
        "2. Gom theo vấn đề. Mỗi ý kiến đếm đúng một lần, tổng các nhóm phải bằng tổng số ý kiến.\n"
        "3. Tách lời khen khỏi lời chê.\n"
        "4. Xếp vấn đề theo số khách và tiền mất nếu biết.\n"
        "5. Mỗi vấn đề trích 1 đến 2 câu nguyên văn.\n"
        "6. Đề xuất một thứ sửa ngay và cách biết là đã tốt hơn.\n"
        "Dưới 10 ý kiến thì nói rõ là còn ít, chưa kết luận chung được.",
        ("social_inbox_read", "file_create"),
        r"khach{4}(?:hay|thuong){1}(?:phan nan|che|khen|hoi|than)|(?:y kien|gop y|phan hoi|danh gia|nhan xet|feedback|review){2}(?:cua )?khach|khach{3}(?:gop y|phan nan){3}(?:gi|nhat)|(?:gom|tong hop|phan loai){4}(?:y kien|gop y|phan hoi|danh gia|feedback)|customer feedback|"
        r"(?:danh gia|review|binh luan|nhan xet){7}(?:che|khen|phan nan|noi gi)|khach (?:che|khen|noi|phan nan)(?: ve)? (?:gi|cai gi|dieu gi|nhieu)|(?:vi sao|tai sao) khach (?:khong mua|khong quay lai|bo di)|"
        r"khach{3}(?:roi bo|bo di|nghi mua)",
    ),
    (
        "biz-tin-tuyen", "Nhân sự", "Mô tả việc và tin tuyển",
        "Cần tuyển người và muốn có tin tuyển dụng.",
        "Đầu vào: việc phải làm, lương, giờ làm, nơi làm. Thiếu thì để trống có đánh dấu.\n"
        "1. Viết 3 kết quả người này cần đạt sau 90 ngày.\n"
        "2. Chọn 4 đến 5 tiêu chí bắt buộc, tách khỏi điều có thì tốt.\n"
        "3. Viết tin: lương, giờ, nơi làm đứng đầu, rồi việc hằng ngày, tiêu chí, cách ứng tuyển. "
        "Bảo hiểm, thưởng, bữa ăn, ngày nghỉ, ca cụ thể, ngày trả lương: chủ chưa nói thì ghi [chủ điền], không tự viết ra, vì người ứng tuyển coi đó là lời hứa.\n"
        "4. Bỏ yêu cầu về giới tính, tuổi, ngoại hình, hôn nhân, thai sản, quê quán nếu công việc không thật sự cần.\n"
        "5. So lương với mức tối thiểu vùng đang áp dụng, tra số mới và ghi nguồn. Thấp hơn thì báo và không để mức đó trong tin.\n"
        "6. Thêm 5 câu hỏi phỏng vấn và một bài thử ngắn, kèm câu trả lời tốt nghe như thế nào.\n"
        "7. Chủ duyệt lương và tin trước khi đăng (người).",
        ("web_search", "social_draft_create", "file_create"),
        r"(?:tin|bai|thong bao|bai dang) tuyen|tuyen dung|(?:can|muon|dang|se) tuyen|tuyen{2}(?:nhan vien|nguoi|ban|cong tac vien|ke toan|tho|quan ly)|mo ta cong viec|job (?:post|description|ad)|hire (?:a|an)|"
        r"(?:thieu|kiem|tim|can|thue){2}(?:nguoi phuc vu|nhan vien|nguoi lam|nguoi ban|phu bep|pha che|thu ngan|nhan su)|(?:bai|tin) (?:kiem|tim) nguoi|"
        r"(?:viet|soan|lam|tao){1}jd|jd (?:cho|vi tri|tuyen)|"
        r"dang tin{3}(?:tuyen|nguoi|nhan vien)|(?:them|tuyen) \d+ (?:ban|nguoi|nhan vien)",
    ),
    (
        "biz-chung-tu-vao", "Kế toán", "Gom chứng từ mua vào",
        "Có nhiều hóa đơn mua vào cần đọc và xếp thành bảng.",
        "Đầu vào: file hoặc ảnh hóa đơn, email có hóa đơn nếu đã kết nối. Chưa có thì xin file.\n"
        "1. Đọc từng hóa đơn: bên bán, mã số thuế, số và ký hiệu, ngày, tiền trước thuế, thuế suất, tiền thuế, tổng. Chỗ không đọc được thì ghi \"không rõ\".\n"
        "2. Kiểm: tiền trước thuế cộng thuế có bằng tổng, có trùng số không, có sai tên hoặc mã số thuế của mình không.\n"
        "3. Gán loại chi phí đề xuất: hàng hóa, vận chuyển, quảng cáo, thuê nhà, thiết bị, khác.\n"
        "4. Làm file Excel theo tháng, có dòng tổng, và một bảng riêng cho hóa đơn cần xem lại.\n"
        "5. Liệt kê khoản chi chưa có hóa đơn nếu có sao kê hoặc sổ chi để so.\n"
        "6. Kế toán xác nhận loại và quyền khấu trừ thuế (người).",
        ("file_create", "gmail_search", "gmail_read", "vision_describe", "drive_search"),
        r"hoa don{1}(?:dau vao|mua vao|mua hang|nhap hang|chi phi)|(?:gom|xep|sap xep|nhap|tong hop|dong|loc){6}(?:hoa don|chung tu|bien lai)|doc{4}(?:may|cac|nhung|dong|xap|het|tat ca|\d+){2}(?:hoa don|chung tu|bien lai)|chung tu{1}(?:dau vao|mua vao|chi phi)|(?:purchase|supplier|vendor) invoices|(?:organi[sz]e|sort) (?:my |the )?(?:receipts|invoices)|"
        r"hoa don dien tu{5}(?:mail|email|excel|bang|file)|(?:hoa don|bien lai){5}(?:ra|vao|thanh) (?:excel|bang|file)|"
        r"(?:chup|may|dong|xap|nhung){2}(?:to )?(?:hoa don|bien lai)|(?:hoa don|bien lai){4}(?:nhap|ghi|luu)",
    ),
    (
        "biz-doi-chieu-ngan-hang", "Tài chính", "Đối chiếu ngân hàng",
        "Có sao kê ngân hàng và cần khớp với đơn, khoản thu hoặc khoản chi.",
        "Đầu vào: sao kê và danh sách đơn hoặc sổ thu chi của cùng kỳ (đọc sổ trong NARNA bằng cash_book_read). Thiếu một trong hai thì xin file.\n"
        "1. Đọc từng dòng tiền: ngày, số tiền, nội dung.\n"
        "2. Ghép theo mã đơn hoặc số điện thoại trong nội dung trước, rồi mới theo số tiền và ngày gần nhau.\n"
        "3. Chia ba nhóm: khớp chắc, chưa chắc (đưa 2 khả năng), không tìm thấy.\n"
        "4. Tiền thu hộ và tiền từ sàn thường là một khoản gộp nhiều đơn và đã trừ phí, nên khớp theo bảng kê của họ.\n"
        "5. Kiểm: số dư đầu kỳ cộng thu trừ chi có bằng số dư cuối kỳ không. Lệch thì nêu đúng số lệch.\n"
        "6. Làm file Excel có ba nhóm trên và dòng tổng.\n"
        "7. Kế toán chọn ở nhóm chưa chắc (người). Không tạo khoản bù để cho khớp.",
        ("cash_book_read", "file_create", "calculator", "sheets_read"),
        r"sao ke|doi (?:chieu|soat){3}(?:ngan hang|tai khoan|tien|cod|thu ho|cong no)|(?:khoan|tien){3}vao{4}(?:cua ai|khong ro|chua biet|chua ro)|(?:khop|so){4}(?:ngan hang|chuyen khoan)|bank (?:statement|reconciliation)|reconcile|"
        r"chuyen khoan{4}khop|khop{2}(?:don|tien|so|sao ke)|(?:tien|chuyen khoan){3}(?:ve|vao){3}(?:du chua|du khong|dung chua|chua)|lech (?:tien|so|quy)|"
        r"(?:san|shopee|tiktok|lazada|ben giao|ghtk|ghn){2}(?:chuyen|tra) tien|tien{7}(?:cua|thuoc) don nao|"
        r"(?:do|doi|so) lai{1}tien",
    ),
    (
        "biz-dong-tien-13", "Tài chính", "Dự báo dòng tiền 13 tuần",
        "Muốn biết những tuần tới có thiếu tiền không.",
        "Đọc sổ thu chi trước (cash_book_read) để biết mức thu chi mỗi tháng. Đầu vào: số dư hôm nay, khoản sẽ thu (ai, bao nhiêu, ngày nào), khoản phải trả (lương, thuê, nhập hàng, thuế, vay), mức tiền tối thiểu muốn giữ. Hỏi gọn trong một lần những khoản còn thiếu.\n"
        "1. Xếp khoản thu theo ngày khách thường trả, không theo hạn trên giấy.\n"
        "2. Tách khoản chắc và khoản chưa chắc. Số chính chỉ tính khoản chắc.\n"
        "3. Mỗi tuần: số dư đầu + thu - chi = số dư cuối. Dùng số dư cuối làm số dư đầu tuần sau.\n"
        "4. Đánh dấu tuần xuống dưới mức tối thiểu, nói thiếu bao nhiêu và vì khoản nào.\n"
        "5. Đề xuất 3 cách kèm số tiền giữ lại được: đòi nợ sớm, xin hoãn khoản chi, giảm nhập hàng.\n"
        "6. Làm file Excel 13 cột tuần có công thức sống.\n"
        "7. Chủ chọn cách (người). Hẹn tuần sau so dự báo với số thật.",
        ("cash_book_read", "file_create", "calculator", "sheets_read"),
        r"dong tien|cash ?flow|(?:thieu|du|het|can){1}tien{4}(?:tra luong|nhap hang|thang toi|tuan toi|thang sau|xoay)|(?:thang|tuan|quy) (?:toi|sau|tiep theo){5}(?:thieu|du|het) tien|(?:con|du) tien{4}(?:bao lau|may thang)|runway|"
        r"(?:con|co) du tien|du tien{2}(?:tra|nhap|dong|xoay)|(?:thieu|het|ket|can) (?:tien|von)|xoay (?:tien|von|vong)",
    ),
    (
        "biz-bao-cao-lai-lo", "Tài chính", "Báo cáo lãi lỗ tháng cho chủ",
        "Muốn biết tháng này cả cửa hàng hoặc công ty lãi hay lỗ và vì sao.",
        "Đầu vào: doanh thu, hàng trả lại, giá vốn, mọi khoản chi của tháng, và tháng trước để so. Người hỏi chưa đưa số thì đọc sổ thu chi (cash_book_read) trước. Sổ ghi tiền ra vào, không phải lãi: vẫn phải xin giá vốn của hàng đã bán. Số liệu shop chỉ có doanh thu 30 ngày.\n"
        "1. Lập bảng một trang: doanh thu thuần, giá vốn, lãi gộp, từng nhóm chi phí, lãi trước thuế.\n"
        "2. Khoản chưa có thì ghi \"chưa có\". Khi còn thiếu giá vốn hoặc chi phí lớn, gọi kết quả là tạm tính và không kết luận lãi hay lỗ.\n"
        "3. So với tháng trước: chênh bao nhiêu, do giá, do số lượng, hay do chi phí.\n"
        "4. Tiền lấy riêng, tiền trả gốc vay và tiền mua hàng còn trong kho không phải chi phí của tháng. Giải thích vì sao lãi khác tiền mặt.\n"
        "5. Nêu 3 việc đáng làm, mỗi việc gắn một con số.\n"
        "6. Làm file Excel nếu chủ cần lưu. Kế toán xác nhận trước khi dùng cho thuế hoặc vay vốn (người).",
        ("cash_book_read", "file_create", "calculator", "sheets_read"),
        r"lai lo|(?:lai|loi) hay (?:lo|la lo)|ket qua kinh doanh|(?:thang|quy|nam) (?:nay|truoc|\d+){5}(?:lai|loi|lo)\b|loi nhuan (?:thang|quy|nam)|(?:profit and loss|p&l|income statement)|"
        r"(?:thang|quy|nam){2}(?:lam an|kinh doanh|buon ban){2}(?:ra sao|the nao|sao roi)|tru{2}(?:het|moi|cac|tat ca){1}(?:chi phi|khoan chi){3}con{1}(?:lai|bao nhieu)|(?:cong ty|cua hang|shop|quan|tiem){5}(?:dang|co|bi) (?:lai|loi|lo)\b",
    ),
    (
        "biz-so-ho-kinh-doanh", "Kế toán", "Sổ và thuế hộ kinh doanh",
        "Hộ kinh doanh cần ghi sổ, theo dõi doanh thu cả năm, hoặc chuẩn bị số khai thuế.",
        "1. Tra quy định đang áp dụng về ngưỡng doanh thu, mức thuế, hóa đơn và mẫu sổ. Ghi nguồn và ngày hiệu lực. Quy định đổi nhiều trong các năm gần đây, nên không trả lời theo trí nhớ.\n"
        "2. Gộp doanh thu mọi kênh từ đầu năm, bỏ khoản trùng. Tiền qua sàn ghi theo giá bán, không ghi theo tiền sàn chuyển về.\n"
        "3. Khoản sàn đã khấu trừ thuế thì để cột riêng.\n"
        "4. So tổng với ngưỡng: còn bao nhiêu, và với tốc độ này thì tháng nào chạm.\n"
        "5. Nếu sắp vượt, liệt kê việc phải làm theo quy định vừa tra và hạn của từng việc.\n"
        "6. Nếu cần sổ, làm file Excel theo mẫu đang áp dụng, có dòng để ghi mỗi ngày.\n"
        "7. Chủ hoặc kế toán kiểm và nộp (người). NARNA không nộp thuế thay.",
        ("web_search", "web_fetch", "file_create", "calculator"),
        r"ho (?:kinh doanh|ca the)|(?:ghi|lam|mo|mau) so (?:ban hang|doanh thu|sach|thu chi|ke toan)|so doanh thu|doanh thu{5}(?:cham|vuot|gan|qua|toi|tren) (?:1|mot|\d+) (?:ty|ti)\b|(?:1|mot) (?:ty|ti){4}(?:thue|phai lam)|thue khoan|household business|"
        r"ban{3}(?:online|qua mang|tren san|hang|shopee|tiktok|facebook){5}(?:dong|nop|chiu|khai|mat) thue|so sach|(?:khai|nop|dong) thue{4}(?:shop|quan|ban hang|online|ca nhan|kinh doanh)|(?:shop|quan|tiem|cua hang){5}(?:dong|nop|khai) thue",
    ),
    (
        "biz-bo-ho-so-ke-toan", "Kế toán", "Bộ hồ sơ gửi kế toán thuê ngoài",
        "Cuối tháng cần gom giấy tờ gửi kế toán dịch vụ.",
        "1. Lập danh sách cần có: hóa đơn bán ra, hóa đơn mua vào, sao kê mọi tài khoản, bảng kê của sàn và bên giao, bảng lương, hợp đồng mới, khoản chi không hóa đơn.\n"
        "2. Đánh dấu cái đã có trong file và kho tài liệu, cái còn thiếu, ai đang giữ.\n"
        "3. Đặt tên file theo mẫu: năm-tháng, loại, bên liên quan.\n"
        "4. Làm bảng kê Excel có số lượng và tổng tiền từng loại để kế toán so.\n"
        "5. Soạn tin nhắc người giữ giấy tờ còn thiếu, có ngày cần.\n"
        "6. Soạn email gửi kế toán, nêu khoản bất thường và câu cần hỏi. Chỉ gửi phần cần, không gửi danh sách khách.\n"
        "7. Chủ duyệt trước khi gửi ra ngoài (người).",
        ("file_create", "drive_search", "gmail_send", "task_create"),
        r"(?:ho so|giay to|chung tu|bo){6}(?:gui|cho|dua|nop){2}ke toan|(?:gui|dua|nop){4}(?:cho )?(?:ben |chi |anh |co )?ke toan|ke toan (?:dich vu|thue ngoai|ngoai)|(?:for|to) (?:my|the) accountant|"
        r"ke toan{4}(?:doi|can|xin|hoi|yeu cau){3}(?:giay to|ho so|chung tu|hoa don|so lieu|gi)|"
        r"(?:chuyen|gui|nop|dua){2}ke toan(?: thue)?|chung tu{6}ke toan",
    ),
    (
        "biz-co-hoi", "Bán hàng", "Theo dõi cơ hội bán",
        "Muốn xem các khách đang thương lượng tới đâu và ai cần nhắn lại.",
        "Đầu vào: danh sách khách đang bàn, giá trị, lần liên hệ cuối, bước tới. Lấy từ CRM nếu đã kết nối, nếu không thì xin danh sách.\n"
        "1. Lập bảng: khách, giá trị, giai đoạn, số ngày im lặng, bước tới, ngày.\n"
        "2. Đánh dấu cơ hội thiếu một trong bốn thứ: người quyết, tiền, ngày, bước tới.\n"
        "3. Giai đoạn đặt theo việc khách đã làm (xin giá, hẹn gặp, xin hợp đồng), không theo cảm giác.\n"
        "4. Chia ba nhóm: chắc, có thể, xa. Tổng tiền từng nhóm, không cộng chung.\n"
        "5. Chọn tối đa 5 khách cần chạm tuần này và soạn tin cho từng người, mỗi tin một lý do cụ thể.\n"
        "6. Cơ hội chết thì đề nghị đóng và ghi lý do.\n"
        "7. Người phụ trách duyệt tin và việc đổi giai đoạn (người).",
        ("hubspot_contacts", "pipedrive_deals", "sheets_read", "task_create", "file_create"),
        r"co hoi ban|pipeline|(?:cac|may|nhung|xem|list){3}deals?|khach{5}(?:dang ban|thuong luong|dam phan|chua chot|toi dau|den dau|chot do)|(?:theo doi|cham){2}khach{2}(?:tiem nang|si|doanh nghiep)|sales opportunit\w*|"
        r"khach{3}(?:hoi gia|hoi|xem hang|xin bao gia){4}(?:chua mua|chua chot|im lang|khong mua|mat hut)|khach{4}(?:im lang|mat hut|chua tra loi)|(?:khach|hop dong){2}sap chot|"
        r"khach{4}bao gia{4}(?:sao roi|the nao|toi dau)",
    ),
    (
        "biz-kho-hop-dong", "Pháp lý", "Kho hợp đồng và ngày hết hạn",
        "Muốn biết hợp đồng nào sắp hết hạn hoặc cần nhắc trước ngày gia hạn.",
        "1. Tìm hợp đồng trong kho tài liệu hoặc xin file. Chưa có hợp đồng nào thì nói rõ, không đoán.\n"
        "2. Đọc từng bản: hai bên, số tiền, ngày ký, ngày hết hạn, điều tự gia hạn, số ngày phải báo trước, mức phạt. Trích đúng câu có ngày.\n"
        "3. Tính ngày cuối phải báo nếu không muốn gia hạn. Ngày này quan trọng hơn ngày hết hạn.\n"
        "4. Lập bảng xếp theo ngày gần nhất, đánh dấu bản sẽ tự gia hạn.\n"
        "5. Người xác nhận các ngày đã đọc (người).\n"
        "6. Sau khi xác nhận, tạo việc nhắc trước 60, 30 và 7 ngày so với ngày cuối phải báo.\n"
        "7. Lưu bản tóm tắt vào kho tài liệu cùng phụ lục.",
        ("knowledge_search", "drive_search", "task_create", "knowledge_ingest", "file_create"),
        r"hop dong{5}(?:het han|gia han|dao han|den han|toi han)|(?:het han|gia han){3}hop dong|(?:kho|danh sach|quan ly|luu){2}hop dong|contracts? (?:expir\w*|renew\w*)|expiring contracts?|"
        r"(?:mat bang|nha|van phong|kho){5}(?:het han thue|het hop dong|den han)|khi nao{3}het{1}hop dong|"
        r"hop dong{5}(?:ngay ket thuc|ngay het|con han|con hieu luc)|(?:liet ke|thong ke|nhung|cac) hop dong",
    ),
    (
        "biz-don-mua", "Mua hàng", "Đơn mua và nhận hàng",
        "Cần đặt hàng nhà cung cấp, hoặc hàng về thiếu, lỗi so với đơn đặt.",
        "Khi đặt hàng:\n"
        "1. Cần: nhà cung cấp, món, số lượng, giá đã chốt, ngày giao, cách trả tiền. Thiếu thì để trống có đánh dấu.\n"
        "2. Làm đơn mua có số riêng theo ngày, bảng món có thành tiền và tổng, điều kiện khi giao thiếu hoặc lỗi.\n"
        "3. Nêu số tiền phải trả và ngày trả để chủ so với tiền đang có.\n"
        "4. Chủ duyệt theo số tiền (người), rồi mới gửi. Soạn sẵn tin gửi và xin xác nhận ngày giao.\n"
        "5. Tạo việc nhắc trước ngày giao 1 đến 2 ngày.\n"
        "Khi nhận hàng:\n"
        "6. Người đếm và kiểm hàng (người). Lập bảng: đặt, nhận, thiếu, lỗi.\n"
        "7. Chỉ trả cho số nhận đạt. Soạn tin báo thiếu, lỗi, kèm ảnh và cách xử lý mong muốn.\n"
        "8. Số tài khoản nhà cung cấp đổi thì phải gọi số cũ để xác nhận trước khi chuyển.",
        ("file_create", "calculator", "task_create", "gmail_send"),
        r"don (?:mua|dat) hang{5}(?:nha cung cap|ncc|xuong|vai|si)|(?:lap|lam|tao|viet) don (?:mua|dat|nhap)|dat hang{3}(?:nha cung cap|ncc|xuong)|(?:hang|xuong|ncc|nha cung cap){4}(?:giao|ve){3}(?:thieu|loi|sai|hong)|purchase order|"
        r"dat (?:them|hang|may){6}(?:xuong|ben|nha cung cap|ncc|moi)|(?:dat|nhap) them{6}(?:cai|kg|thung|hop|bo|don)|(?:kiem|dem|nhan) hang{2}(?:ve|nhap|moi)|"
        r"(?:lam|tao|gui|soan|viet) po|po{1}(?:gui|cho)",
    ),
    (
        "biz-cham-cong-luong", "Nhân sự", "Chấm công và bảng lương",
        "Cần bảng chấm công hoặc tính lương cho nhân viên.",
        "Đầu vào: ngày công, làm thêm, phép, lương cơ bản, phụ cấp, hoa hồng, tạm ứng, người phụ thuộc. Hỏi gọn trong một lần phần còn thiếu.\n"
        "1. Chỉ cần mẫu chấm công thì làm file Excel ngay, mỗi người một dòng, mỗi ngày một cột, có cột tổng.\n"
        "2. Để tính lương, tra mức đang áp dụng: bảo hiểm, giảm trừ gia cảnh, thuế thu nhập cá nhân, lương tối thiểu vùng, hệ số làm thêm. Ghi nguồn và ngày hiệu lực. Các mức này đổi theo năm.\n"
        "3. Tính từng người, từng dòng: lương theo công, làm thêm, phụ cấp, hoa hồng, trừ bảo hiểm, thuế, tạm ứng, thực nhận.\n"
        "4. So với tháng trước, giải thích người nào lệch nhiều.\n"
        "5. Người lao động xác nhận công (người). Kế toán duyệt bảng (người). Chủ chuyển tiền (người).\n"
        "6. Phiếu lương làm riêng cho từng người. Không đưa lương của người này vào tin của người khác.",
        ("web_search", "file_create", "calculator", "sheets_read"),
        r"(?:tinh|bang|phieu|tra) luong|cham cong|luong{3}(?:nhan vien|thang nay|thang \d+)|payroll|timesheets?|"
        r"(?:lam them|tang ca|nghi){4}(?:gio|tieng|ngay|buoi){5}luong|luong{4}(?:bao nhieu|the nao|sao)|(?:tru|tinh|cong) (?:luong|cong|ngay cong)|bang cong|"
        r"chia (?:luong|hoa hong)",
    ),
)


def _pattern(words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + re.sub(r"\{(\d)\}", r"(?: [^\\s.!?]+){0,\1} ", words) + r")\b")


_CALLS = {spec[0]: _pattern(spec[6]) for spec in _SPECS}
_TOOLS = {spec[0]: spec[5] for spec in _SPECS}

BUSINESS_SKILLS: tuple[dict[str, Any], ...] = tuple(
    {
        "skillId": skill_id,
        "department": department,
        "name": name,
        "whenToUse": when,
        "body": body + _SHARED,
        "tags": [*TAGS, department],
    }
    for skill_id, department, name, when, body, _tools, _words in _SPECS
)


def business_score(skill_id: str, message: str) -> int:
    """How many different ways the message names this job. 0 means it does not."""
    pattern = _CALLS.get(skill_id)
    if pattern is None:
        return 0
    return len({match.group(0) for match in pattern.finditer(fold(message)[:600])})


def business_tools(message: str) -> list[str]:
    """Tools the jobs named in the message need, so that they are offered from the first step."""
    ranked = sorted(((-business_score(skill_id, message), order, skill_id) for order, skill_id in enumerate(_CALLS)))
    names = [name for score, _order, skill_id in ranked[:2] if score for name in _TOOLS[skill_id]]
    return list(dict.fromkeys(names))


def ensure_business_skills(workspace: str | Path) -> list[dict[str, Any]]:
    store = SkillStore(workspace)
    rows = []
    for spec in BUSINESS_SKILLS:
        existing = store.get(spec["skillId"])
        if existing and all(existing.get(key) == spec[key] for key in ("name", "body", "whenToUse", "tags")):
            rows.append(existing)
            continue
        rows.append(
            store.save(
                skill_id=spec["skillId"],
                name=spec["name"],
                body=spec["body"],
                tags=list(spec["tags"]),
                description=spec["whenToUse"],
                when_to_use=spec["whenToUse"],
            )
        )
    return rows
