import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import PaymentQr from "../components/PaymentQr";
import "./quote.css";

type Quote = {
  code: string; title: string; customer: string; items: { name: string; unit: string; quantity: number; unitPrice: number | null }[];
  discount: number; vatPercent: number | null; vat: number; total: number; paid: number; owed: number; note: string; dueOn: string; createdOn: string;
  seller: string; sellerPhone: string; sellerAddress: string; sellerTaxCode: string; bank: { name: string; accountNo: string; accountName: string } | null; qr: string | null;
};

const API = import.meta.env.VITE_API_URL || "";
const vnd = (value: number) => `${Math.round(value).toLocaleString("vi-VN")}đ`;
const day = (iso: string) => iso.split("-").reverse().join("/");

/** What a customer opens from the link: the quote, and the code that pays straight into the seller's bank account. */
export default function QuotePage() {
  const { id = "" } = useParams();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  const path = `${API}/v1/public/customer-quotes/${encodeURIComponent(id)}`;

  useEffect(() => {
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex";
    document.head.appendChild(robots);
    fetch(path)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 404 ? "Không tìm thấy báo giá này. Hãy hỏi lại người bán." : "Chưa tải được báo giá, bạn thử lại sau nhé."))))
      .then((data: Quote) => { setQuote(data); document.title = `Báo giá ${data.code}`; })
      .catch((e: Error) => setError(e.message));
    return () => robots.remove();
  }, [path]);

  if (error) return <div className="quote-page"><p role="alert">{error}</p></div>;
  if (!quote) return <div className="quote-page" aria-live="polite" />;
  const copy = (text: string) => void navigator.clipboard?.writeText(text).then(() => setCopied(text), () => undefined);

  return (
    <div className="quote-page">
      <article>
        <header>
          <strong>{quote.seller}</strong>
          {quote.sellerAddress ? <span>{quote.sellerAddress}</span> : null}
          {quote.sellerPhone ? <a href={`tel:${quote.sellerPhone}`}>{quote.sellerPhone}</a> : null}
          {quote.sellerTaxCode ? <span>MST {quote.sellerTaxCode}</span> : null}
        </header>
        <h1>Báo giá {quote.code}</h1>
        <p>Gửi {quote.customer}, ngày {day(quote.createdOn)}{quote.title ? `. ${quote.title}` : ""}</p>
        <ul>
          {quote.items.map((row, index) => (
            <li key={index}>
              <span>{row.name}<small>{String(row.quantity).replace(".", ",")} {row.unit} × {vnd(row.unitPrice || 0)}</small></span>
              <b>{vnd(row.quantity * (row.unitPrice || 0))}</b>
            </li>
          ))}
          {quote.discount ? <li><span>Giảm giá</span><b>-{vnd(quote.discount)}</b></li> : null}
          {quote.vatPercent !== null ? <li><span>VAT {String(quote.vatPercent).replace(".", ",")}%</span><b>{vnd(quote.vat)}</b></li> : null}
          <li className="quote-total"><span>Tổng cộng</span><b>{vnd(quote.total)}</b></li>
          {quote.paid ? <li><span>Đã thanh toán</span><b>{vnd(quote.paid)}</b></li> : null}
        </ul>
        {quote.note ? <p className="quote-note">{quote.note}</p> : null}
        {quote.owed === 0 ? <p className="quote-done" role="status">Đã thanh toán đủ. Cảm ơn quý khách.</p> : (
          <section>
            <h2>Cần thanh toán {vnd(quote.owed)}{quote.dueOn ? `, hạn ${day(quote.dueOn)}` : ""}</h2>
            {quote.qr && quote.bank ? (
              <>
                <PaymentQr payload={quote.qr} label="Quét bằng ứng dụng ngân hàng" size={220} />
                <dl>
                  <dt>Ngân hàng</dt><dd>{quote.bank.name}</dd>
                  <dt>Số tài khoản</dt><dd>{quote.bank.accountNo} <button type="button" onClick={() => copy(quote.bank!.accountNo)}>{copied === quote.bank.accountNo ? "Đã chép" : "Chép"}</button></dd>
                  <dt>Chủ tài khoản</dt><dd>{quote.bank.accountName}</dd>
                  <dt>Nội dung</dt><dd>{quote.code} <button type="button" onClick={() => copy(quote.code)}>{copied === quote.code ? "Đã chép" : "Chép"}</button></dd>
                </dl>
                <p className="quote-small">Kiểm tra đúng tên chủ tài khoản trước khi chuyển.</p>
              </>
            ) : <p>Liên hệ người bán để nhận cách thanh toán.</p>}
          </section>
        )}
        <a className="quote-pdf" href={`${path}/pdf`}>Tải PDF</a>
        <p className="quote-small">Người bán lập báo giá này trên NARNA. NARNA không giữ tiền của bạn.</p>
      </article>
    </div>
  );
}
