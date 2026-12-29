import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import PaymentQr from "../components/PaymentQr";
import "./voucher.css";

type Voucher = { shop: string; code: string; offer: string; terms: string; personal: boolean; problem: string | null; chat: string | null };

/** The voucher a customer opens from a link. Shown on phones, so everything fits one screen. */
export default function VoucherPage() {
  const { token = "" } = useParams();
  const [v, setV] = useState<Voucher | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetch(`${import.meta.env.VITE_API_URL || ""}/v1/shop/public/vouchers/${encodeURIComponent(token)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 404 ? "Không tìm thấy voucher này." : "Chưa tải được voucher, bạn thử lại sau nhé."))))
      .then((data: Voucher) => {
        setV(data);
        document.title = `Voucher ${data.shop}`;
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [token]);

  if (error) return <div className="voucher-page"><p role="alert">{error}</p></div>;
  if (!v) return <div className="voucher-page" aria-live="polite" />;
  const copy = () => void navigator.clipboard?.writeText(v.code).then(() => setCopied(true), () => undefined);

  return (
    <div className="voucher-page">
      <article className={`voucher-ticket ${v.problem ? "voucher-off" : ""}`}>
        <p className="voucher-shop">{v.shop}</p>
        <h1>{v.offer.charAt(0).toUpperCase() + v.offer.slice(1)}</h1>
        <p>{v.terms.charAt(0).toUpperCase() + v.terms.slice(1)}{v.personal ? ". Dùng một lần." : "."}</p>
        <div className="voucher-code">
          <strong>{v.code}</strong>
          {!v.problem && <button type="button" onClick={copy}>{copied ? "Đã chép" : "Chép mã"}</button>}
        </div>
        {v.problem ? <p role="status"><strong>{v.problem}.</strong></p> : (
          <>
            {v.chat && <a className="voucher-chat" href={v.chat}>Nhắn shop để dùng mã</a>}
            <PaymentQr payload={v.code} label="Mua tại cửa hàng thì đưa mã này cho nhân viên" size={150} />
          </>
        )}
      </article>
    </div>
  );
}
