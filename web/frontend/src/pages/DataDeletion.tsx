import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BRAND } from "../brand";

type Status = { status: string; deleted_conversations: number; requested_at: string };

export default function DataDeletion() {
  const [params] = useSearchParams();
  const code = params.get("code");
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!code) return;
    fetch(`${import.meta.env.VITE_API_URL || ""}/v1/shop/data-deletion/status?code=${encodeURIComponent(code)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("Không tìm thấy mã xác nhận này."))))
      .then(setStatus)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [code]);

  return (
    <div className="layout-wide legal-page">
      <header className="page-header">
        <p className="pill-label">Legal</p>
        <h1>Xóa dữ liệu người dùng / User Data Deletion</h1>
      </header>

      {code && (
        <div className="card" role="status">
          <h2>Trạng thái yêu cầu xóa dữ liệu</h2>
          <p>Mã xác nhận: <code>{code}</code></p>
          {error && <p className="error">{error}</p>}
          {status && (
            <p>
              Trạng thái: <strong>{status.status === "completed" ? "Đã hoàn tất" : status.status}</strong> · Đã xóa {status.deleted_conversations} hội thoại
              {status.requested_at ? ` · yêu cầu lúc ${new Date(status.requested_at).toLocaleString("vi-VN")}` : ""}.
            </p>
          )}
        </div>
      )}

      <h2>Dữ liệu chúng tôi lưu khi bạn nhắn tin cho một Page dùng NaNa Shop</h2>
      <p>
        Khi bạn nhắn tin hoặc bình luận trên một Facebook Page sử dụng trợ lý NaNa, chúng tôi lưu mã định danh Messenger của bạn (Page-scoped ID),
        nội dung tin nhắn/bình luận và — nếu bạn đặt hàng — họ tên, số điện thoại, địa chỉ giao hàng bạn cung cấp. Dữ liệu này thuộc về shop và chỉ
        dùng để trả lời bạn, xử lý đơn hàng và báo cáo cho chủ shop.
      </p>

      <h2>Cách yêu cầu xóa dữ liệu</h2>
      <ol>
        <li>
          <strong>Qua Facebook:</strong> vào Cài đặt &amp; quyền riêng tư → Cài đặt → Ứng dụng và trang web, gỡ ứng dụng NaNa. Facebook sẽ gửi yêu cầu xóa dữ
          liệu tự động tới chúng tôi; bạn nhận mã xác nhận và có thể kiểm tra trạng thái tại trang này.
        </li>
        <li>
          <strong>Qua email:</strong> gửi email tới <a href={`mailto:${BRAND.contactEmail}`}>{BRAND.contactEmail}</a> với tiêu đề «Xóa dữ liệu» kèm tên Page bạn đã
          nhắn tin và (nếu có) số điện thoại đã dùng khi đặt hàng. Chúng tôi xử lý trong vòng 30 ngày.
        </li>
        <li>
          <strong>Chủ shop</strong> có thể xóa hội thoại của một khách hàng trực tiếp trong không gian làm việc NaNa Shop.
        </li>
      </ol>
      <p>
        Khi xóa, hội thoại, tin nhắn và bình luận liên quan bị xóa vĩnh viễn; thông tin cá nhân trong đơn hàng (tên, số điện thoại, địa chỉ, ghi chú) được ẩn danh hóa.
      </p>

      <h2>English summary</h2>
      <p>
        NaNa Shop stores your Page-scoped Messenger ID, your messages/comments on Pages that use NaNa, and any order details you provide (name, phone,
        address). To delete it, remove the NaNa app in Facebook (Settings → Apps and Websites) — Facebook notifies us automatically and you receive a
        confirmation code — or email <a href={`mailto:${BRAND.contactEmail}`}>{BRAND.contactEmail}</a>. Deletion removes conversations and messages and
        anonymises order personal data.
      </p>

      <p className="section-desc legal-page-footer">
        <Link to="/privacy">Privacy Policy</Link> · <Link to="/terms">Terms of Service</Link> · <Link to="/">Home</Link>
      </p>
    </div>
  );
}
