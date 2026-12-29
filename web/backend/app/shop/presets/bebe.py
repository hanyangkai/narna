"""BEBE STORE - secondary demo preset (retail clearance shop).

Only facts from the pilot audit are included. Everything the audit lists as missing (opening hours,
shipping/COD, payment, returns, buy-back pricing, consignment rules, stock) is deliberately EMPTY so
the bot hands those questions to a human instead of inventing answers.
"""

BEBE = {
    "key": "bebe",
    "demo": True,  # sample data: only this preset's own Page may answer from it
    "title": "BEBE STORE (Bán lẻ mẹ & bé)",
    "subtitle": "Demo cửa hàng bán lẻ — thanh lý tã & băng vệ sinh",
    "shop_name": "BEBE STORE",
    "page_id": "100069381623482",
    "page_url": "https://www.facebook.com/profile.php?id=100069381623482",
    "knowledge": {
        "shop_name": "BEBE STORE",
        "business_type": "retail",
        "address": "Ruby City 3, Phúc Lợi, Long Biên, Hà Nội",
        "hotline": "0906112891",
        "tone": "gọi khách là «mẹ», xưng «Bebe»; thân thiện, ngắn gọn",
        "greeting": "Dạ Bebe chào mẹ ạ! Mẹ cần Bebe tư vấn sản phẩm nào ạ?",
        "products": [
            {"name": "Tã quần 3 size M, L, XL", "price": 149000, "old_price": 235000,
             "aliases": ["ta quan size m", "ta quan m l xl"], "note": "Giá thanh lý"},
            {"name": "Tã quần 3 size L, XL, XXL", "price": 139000, "old_price": 225000,
             "aliases": ["ta quan size xxl", "ta quan l xl xxl"], "note": "Giá thanh lý"},
            {"name": "Băng vệ sinh gói nhỏ", "price": 28000, "old_price": 35000,
             "aliases": ["bvs goi nho", "bang ve sinh goi nho"], "note": "Combo 5+1"},
            {"name": "Băng vệ sinh Beauty Hip", "price": 80000, "old_price": 99000,
             "aliases": ["bvs beauty hip", "beauty hip"],
             "combos": [{"label": "Combo 2 gói", "price": 145000}]},
            {"name": "Băng vệ sinh Comfy Night", "price": 65000, "old_price": 89000,
             "aliases": ["bvs comfy night", "comfy night"],
             "combos": [{"label": "Combo 2 bịch", "price": 110000}]},
        ],
        "promos": ["Thanh lý tã quần và băng vệ sinh (giá đã giảm so với giá cũ)."],
        "never_do": [
            "Không bịa giờ mở cửa, phí ship/COD, đổi trả, giá thu mua lại, quy định ký gửi: nếu chưa có trong kiến thức → chuyển nhân viên. Không bịa tồn kho: nếu sản phẩm chưa ghi tồn kho thì trả lời theo size đã nhập và nói shop xác nhận lại tồn kho.",
        ],
        # intentionally empty -> guardrails hand these off to a human:
        "opening_hours": "", "shipping_policy": "", "payment_policy": "", "return_policy": "",
        "buyback_policy": "", "consignment_policy": "",
    },
}
