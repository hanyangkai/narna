# Nana Shop lên App Store — các bước

Bản App Store của app iOS (`org.narna.mobile`) là **Nana Shop**: app cho chủ shop bán qua Facebook Page.
Mở app là vào thẳng Nana Shop. Phần điều khiển agent trên máy tính (pair QR, duyệt lệnh shell, voice)
vẫn nằm trong code nhưng bị tắt bằng `AppEdition.appStoreShopOnly` (`NARNA/ShopCore/ShopTransport.swift`).

## Những gì đã sửa để qua duyệt

| Luật Apple | Đã làm |
|---|---|
| 4.2 (không phải web bọc app) | App SwiftUI native: inbox, đơn hàng, tổng quan, trợ lý, kiến thức shop, bài đăng Page |
| 2.1 (reviewer phải dùng được) | Tài khoản demo có dữ liệu mẫu: `python -m app.shop.review_demo` trên server |
| 3.1.1 (không mua ngoài app) | Không hiện giá, nút nâng cấp, VietQR hay link mua gói. Chỉ hiện gói hiện tại + hạn mức. Màn Quảng cáo / Tiện ích (cần gói trả phí) chỉ hiện khi shop đã có gói đó |
| 5.1.1(v) (xoá tài khoản) | Thêm → Xoá tài khoản → gọi `DELETE /v1/auth/account`, xoá org, mọi shop và dữ liệu |
| 2.3 (metadata trung thực) | Mô tả chỉ nói Facebook Page (kênh đang chạy thật), không nhắc kênh early access, không quảng cáo tính năng trả phí |
| Privacy manifest | `NARNA/PrivacyInfo.xcprivacy` (email, tên, nội dung người dùng; UserDefaults CA92.1; không tracking) |
| Icon | `AppIcon-1024.png` full-bleed, không alpha |

## Anh cần làm (theo thứ tự)

1. **Merge PR rồi deploy backend** lên VPS (endpoint xoá tài khoản phải chạy trên `api.narna.org` trước khi nộp).
2. **Tạo tài khoản demo** trên VPS:
   `docker compose exec api python -m app.shop.review_demo --email appreview@narna.org`
   Lệnh in ra `api_key` một lần. Giữ lại để dán ở bước 6.
3. **Apple Developer**: đăng nhập developer.apple.com, tạo App ID `org.narna.mobile` nếu chưa có.
4. **App Store Connect → My Apps → +**: tên `Nana Shop: AI bán hàng`, ngôn ngữ chính **Vietnamese**,
   bundle `org.narna.mobile`, SKU `nana-shop-ios`. Category: Business.
5. **Build trên Mac** (Xcode 16+): mở `apps/mobile-ios/NARNA/NARNA.xcodeproj`, Signing → chọn Team cho cả hai
   target `NARNA` và `NanaShopWidget` (widget màn hình chính),
   Product → Archive → Distribute → App Store Connect. (Hoặc `bundle exec fastlane ios release` từ
   `apps/mobile-ios` nếu đã có API key ASC.)
6. **Điền form ASC**:
   - Mô tả, từ khoá, subtitle: copy từ `fastlane/metadata/vi/` và `en-US/`.
   - App Review Information → Notes: copy `fastlane/metadata/review_information/notes.txt`,
     thay `<REVIEW_API_KEY>` bằng key ở bước 2. Bỏ tick "Sign-in required" hoặc ghi "see notes".
   - App Privacy: Email, Name, Other User Content — Linked to user, App Functionality, không tracking.
   - Pricing: Free. Age rating: 4+. Export compliance: không dùng mã hoá riêng (đã khai trong Info.plist).
7. **Screenshots** (bắt buộc iPhone 6.9", 1320×2868): chạy app trên simulator iPhone 16 Pro Max,
   đăng nhập bằng key demo, chụp 4–5 màn: Tổng quan, Inbox, một hội thoại, Đơn hàng, Trợ lý Nana.
8. **Submit for Review**.

## Nếu bị từ chối

- 4.2 / "giống app khác": trả lời trong Resolution Center rằng đây là console cho dịch vụ Nana của
  chính mình, nêu các màn native ở trên, đính kèm video quay màn hình 30 giây.
- 3.1.1: kiểm tra lại không còn chữ "nâng cấp" / giá ở màn nào reviewer thấy.
