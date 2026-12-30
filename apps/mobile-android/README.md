# Nana Shop cho Android

App Android cho chủ shop dùng NARNA, cùng chức năng với app iOS (`apps/mobile-ios`) và bản web.
Viết bằng Kotlin + Jetpack Compose, gọi cùng API `/v1/shop` và `/v1/auth` ở `https://api.narna.org`.

## 5 mục, giống menu web

| Tab | Có gì |
|---|---|
| Chat | Nói chuyện với Nana, gợi ý câu hỏi, ô nhập luôn nằm trên bàn phím |
| Việc | Cần duyệt (duyệt / từ chối), Công việc (thêm, xong, giao AI làm), luồng việc, dự án, nhật ký |
| Đội AI | Nhân viên AI có sẵn, nhân viên AI của shop (bật/tắt), trung tâm điều hành, kỹ năng |
| Bán hàng | Số đơn hôm nay, hộp thư (trả lời khách, tạm dừng bot), đơn hàng (đổi trạng thái), sản phẩm, tồn kho, khách hàng, số liệu |
| Cài đặt | Kiến thức shop, gói & hạn mức (không hiện giá), thành viên, kết nối, đổi shop, đăng xuất, xóa tài khoản |

Nhân viên (role `staff`) chỉ thấy hộp thư, bình luận, tồn kho, khách hàng, giao hàng. Quản lý thấy tất cả trừ Bảo mật.
Danh sách trang và tab nằm ở `data/Catalog.kt`, giống `ShopModuleCatalog.swift` bên iOS.

## Màn hình chính

- Widget "Hôm nay" (`widget/TodayWidget.kt`): đơn mới, khách chờ, việc cần duyệt. Chỉ có số, không có tên hay tin nhắn khách. Tự cập nhật khoảng 30 phút một lần và mỗi khi mở app.
- "App đã chia sẻ" (`ui/SharedApps.kt`): đưa app của chủ shop ra màn hình chính. App mở bằng trình duyệt, không chạy trong Nana Shop, vì đó là code người khác viết được.

## Code

- `data/ShopApi.kt`: gọi API (OkHttp + kotlinx.serialization), lỗi 401 thì tự đăng xuất.
- `data/ShopSession.kt`: đăng nhập, danh sách shop, shop đang chọn, vai trò.
- `data/SecureStore.kt`: khóa API được mã hóa bằng Android Keystore.
- `ui/`: các màn hình Compose. `NanaApp.kt` là khung 5 tab, thanh dưới tự ẩn khi mở bàn phím.
- Test: `app/src/test` (chạy trên JVM, có MockWebServer).

## Build

Cần JDK 17 và Android SDK 36.

```
./gradlew :app:testDebugUnitTest :app:assembleDebug
```

CI: `.github/workflows/android-ci.yml` chạy test, lint, build APK debug và AAB release (chưa ký) mỗi khi sửa `apps/mobile-android`.

## Đưa lên Google Play

1. Tạo tài khoản Google Play Console (phí một lần 25 USD). Tài khoản cá nhân mới phải cho 12 người thử kín 14 ngày trước khi lên production; tài khoản tổ chức thì không.
2. Tạo khóa upload mới trên máy của bạn (không dùng khóa cũ, mật khẩu cũ từng nằm trong repo):
   `keytool -genkeypair -v -keystore nana-upload.jks -alias nana -keyalg RSA -keysize 4096 -validity 10000`
   Giữ file `.jks` và mật khẩu ở chỗ riêng, không đưa lên GitHub.
3. Build bản ký:
   ```
   export ANDROID_KEYSTORE_PATH=/đường/dẫn/nana-upload.jks
   export ANDROID_KEYSTORE_PASSWORD=...
   export ANDROID_KEY_ALIAS=nana
   export ANDROID_KEY_PASSWORD=...
   ./gradlew :app:bundleRelease
   ```
   File ra: `app/build/outputs/bundle/release/app-release.aab`. Bật Play App Signing khi tải lên lần đầu.
4. Trong Play Console điền: mô tả (có sẵn ở `fastlane/metadata/android/vi` và `en-US`), chính sách quyền riêng tư `https://narna.org/privacy`,
   link xóa dữ liệu `https://narna.org/data-deletion`, mục An toàn dữ liệu (email, tên, tin nhắn khách, đơn hàng; mã hóa khi truyền; người dùng xóa được tài khoản trong app),
   và tài khoản demo cho người duyệt (tạo bằng `python -m app.shop.review_demo` trên VPS, giống bản iOS).
5. Tải AAB lên kênh Internal testing trước, thử trên máy thật, rồi mới đẩy lên Production.

App không bán gói trong app và không có nút mua bên ngoài, nên không cần Google Play Billing.
