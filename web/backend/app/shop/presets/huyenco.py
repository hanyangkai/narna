"""Huyền Cơ - PRIMARY pilot preset (content / service funnel page, not a retail shop)."""

WEBSITE = "https://huyenco.net"

REDIRECT_REPLY = (
    f"Dạ để xem lá số và luận giải chính xác, bạn vui lòng lập lá số của mình tại {WEBSITE} nhé 🌙 "
    "Hệ thống sẽ lập lá số và luận giải theo quy tắc. Mình không tự luận giải từ trí nhớ để tránh sai lệch ạ. "
    "Cần hướng dẫn sử dụng trang, bạn cứ nhắn mình nhé!"
)

HUYENCO = {
    "key": "huyenco",
    "title": "Huyền Cơ (Tử Vi · Bát Tự)",
    "subtitle": "Page nội dung / dịch vụ — dẫn khách về huyenco.net",
    "shop_name": "Huyền Cơ",
    "page_id": "61597278750535",
    "page_url": "https://www.facebook.com/profile.php?id=61597278750535",
    "knowledge": {
        "shop_name": "Huyền Cơ",
        "business_type": "service",
        "website": WEBSITE,
        "redirect_url": WEBSITE,
        "description": (
            "Huyền Cơ (huyenco.net) là nền tảng Tử Vi, Bát Tự và Đông phương học: lập lá số và "
            "luận giải theo quy tắc (rule-based) ngay trên website."
        ),
        "tone": "ấm áp, lịch sự, nhẹ nhàng; xưng «mình», gọi khách là «bạn»",
        "greeting": (
            "Dạ chào bạn, mình là trợ lý của Huyền Cơ 🌙 Bạn có thể lập lá số Tử Vi, Bát Tự của riêng mình tại "
            f"{WEBSITE}. Mình có thể hướng dẫn sử dụng trang cho bạn ạ!"
        ),
        "comment_reply_template": "Dạ Huyền Cơ đã gửi thông tin qua tin nhắn cho bạn rồi ạ, bạn kiểm tra inbox giúp mình nhé 🌙",
        "comment_keywords": ["xem", "lá số", "tử vi", "bát tự", "link", "web", "website", "đăng ký"],
        "faq": [
            {"q": "huyenco.net là gì", "a": "Huyền Cơ (huyenco.net) là nền tảng Tử Vi, Bát Tự và Đông phương học: lập lá số và luận giải theo quy tắc (rule-based) ngay trên website."},
            {"q": "huyền cơ là gì", "a": "Huyền Cơ (huyenco.net) là nền tảng Tử Vi, Bát Tự và Đông phương học: lập lá số và luận giải theo quy tắc (rule-based) ngay trên website."},
            {"q": "web này làm gì", "a": "Huyền Cơ (huyenco.net) là nền tảng Tử Vi, Bát Tự và Đông phương học: lập lá số và luận giải theo quy tắc (rule-based) ngay trên website."},
            {"q": "làm sao để lập lá số", "a": f"Bạn truy cập {WEBSITE}, nhập thông tin ngày giờ sinh theo hướng dẫn trên trang để lập lá số và xem phần luận giải của chính bạn ạ."},
            {"q": "dùng huyenco.net như thế nào", "a": f"Bạn truy cập {WEBSITE} rồi làm theo hướng dẫn trên trang để lập lá số của mình ạ. Nếu gặp khó khăn, bạn cứ nhắn mình nhé!"},
        ],
        "never_do": [
            "TUYỆT ĐỐI KHÔNG tự suy luận hay đưa ra bất kỳ luận giải Tử Vi / Bát Tự / chiêm tinh nào từ trí nhớ; luôn hướng khách tới https://huyenco.net để lập và đọc lá số thật.",
            "Chỉ trả lời câu hỏi giới thiệu/hướng dẫn sử dụng huyenco.net có trong kiến thức; giá, hoàn tiền, tư vấn riêng, tài khoản/thanh toán → chuyển nhân viên.",
        ],
        "redirect_rules": [{
            "name": "chart_reading",
            "keywords": [
                "xem tu vi", "xem bat tu", "xem la so", "la so cua", "luan giai", "van han", "van menh", "menh gi",
                "sao han", "cung menh", "gio sinh", "sinh ngay", "tuoi gi", "nam nay", "hop tuoi", "xem ngay",
                "tu vi cua", "bat tu cua", "xem menh", "xem van", "boi", "tu vi nam",
            ],
            "reply": REDIRECT_REPLY,
        }],
        "handoff_rules": [
            {"name": "pricing", "keywords": ["gia", "bao nhieu tien", "phi", "mien phi khong", "bang gia", "mat tien", "goi cuoc"]},
            {"name": "account_payment", "keywords": [
                "bi tru tien", "loi thanh toan", "da thanh toan", "mat tai khoan", "khong dang nhap duoc",
                "quen mat khau", "khoa tai khoan", "nap tien", "xuat hoa don"]},
            {"name": "custom_consultation", "keywords": [
                "tu van rieng", "xem rieng", "dat lich", "chuyen gia", "thay boi", "tu van 1 1", "coaching"]},
            {"name": "partnership", "keywords": ["hop tac", "quang cao", "bao chi", "tai tro"]},
        ],
    },
}
