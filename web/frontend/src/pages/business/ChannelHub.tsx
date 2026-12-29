import { createRef, lazy, Suspense, useMemo, useRef } from "react";
import { AnimatedBeam } from "../../components/fx/AnimatedBeam";
import { prefersReducedMotion } from "../../components/fx/easing";
import type { ChannelStatus } from "./content";
import type { Lang } from "./seo";

const GlassButton = lazy(() => import("../../components/fx/GlassButton"));

const TEXT: Record<Lang, { outcomes: string[]; open: string; note: string }> = {
  vi: {
    outcomes: ["Câu trả lời cho khách", "Đơn chờ bạn duyệt", "Hồ sơ khách hàng", "Việc cần người thật"],
    open: "Xem Nana làm gì",
    note: "Đường sáng là kênh đang chạy. Đường đứt là kênh mở dần theo duyệt của từng nền tảng.",
  },
  en: {
    outcomes: ["Replies to customers", "Orders for you to approve", "Customer records", "Work that needs a person"],
    open: "See what Nana does",
    note: "A lit line is a channel running today. A dashed line opens as that platform approves our app.",
  },
};

/** Channels on the left, Nana in the middle, what the business gets on the right. */
export default function ChannelHub({ lang, channels }: { lang: Lang; channels: { key: string; name: string; status: ChannelStatus }[] }) {
  const text = TEXT[lang];
  const box = useRef<HTMLDivElement>(null);
  const node = useRef<HTMLDivElement>(null);
  const from = useMemo(() => channels.map(() => createRef<HTMLLIElement>()), [channels]);
  const to = useMemo(() => text.outcomes.map(() => createRef<HTMLLIElement>()), [text]);
  const open = () => document.getElementById("tro-ly")?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth" });

  return (
    <figure className="biz-hub">
      <div className="biz-hub-stage" ref={box}>
        {channels.map((channel, i) => (
          <AnimatedBeam key={channel.key} containerRef={box} fromRef={from[i]} toRef={node} idle={channel.status !== "live"} curvature={(channels.length / 2 - i) * 8} />
        ))}
        {text.outcomes.map((outcome, i) => (
          <AnimatedBeam key={outcome} containerRef={box} fromRef={node} toRef={to[i]} delay={0.8 + i * 0.5} />
        ))}
        <ul>
          {channels.map((channel, i) => <li key={channel.key} ref={from[i]} className={`is-${channel.status}`}>{channel.name}</li>)}
        </ul>
        <div className="biz-hub-node" ref={node}>
          <Suspense fallback={null}><GlassButton large light={false} label={text.open} onClick={open}>Nana</GlassButton></Suspense>
        </div>
        <ul>
          {text.outcomes.map((outcome, i) => <li key={outcome} ref={to[i]}>{outcome}</li>)}
        </ul>
      </div>
      <figcaption>{text.note}</figcaption>
    </figure>
  );
}
