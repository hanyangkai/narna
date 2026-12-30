import NumberFlow, { type Format } from "@number-flow/react";

/** A number whose digits roll when it changes. Screen readers get the plain number. */
export function Num({ value, lang = "vi", format, prefix, suffix, className }: {
  value: number;
  lang?: "vi" | "en";
  format?: Format;
  prefix?: string;
  suffix?: string;
  className?: string;
}) {
  return (
    <NumberFlow
      className={className}
      value={value}
      locales={lang === "en" ? "en-US" : "vi-VN"}
      format={format}
      prefix={prefix}
      suffix={suffix}
      transformTiming={{ duration: 650, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }}
      willChange
    />
  );
}

/** Money in the same shape as formatMoney: VND is written 1.250.000đ. An unknown amount stays a dash. */
export function Money({ value, currency = "VND", lang = "vi" }: { value: number | null | undefined; currency?: string; lang?: "vi" | "en" }) {
  if (value === null || value === undefined) return <>—</>;
  if (!currency || currency === "VND") return <Num value={Math.round(value)} suffix="đ" />;
  if (!/^[A-Za-z]{3}$/.test(currency)) return <>{`${value} ${currency}`}</>;
  return <Num value={value} lang={lang} format={{ style: "currency", currency }} />;
}
