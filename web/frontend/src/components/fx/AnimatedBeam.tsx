// Adapted from Magic UI (https://github.com/magicuidesign/magicui). MIT, (c) Magic UI. See THIRD_PARTY_NOTICES.md.
import { useEffect, useId, useState, type RefObject } from "react";
import { motion, useReducedMotion } from "motion/react";
import { EASE } from "./easing";

/** A line between two elements with light running along it. All refs must sit inside the container. */
export function AnimatedBeam({ containerRef, fromRef, toRef, duration = 4, delay = 0, reverse = false, idle = false }: {
  containerRef: RefObject<HTMLElement>;
  fromRef: RefObject<HTMLElement>;
  toRef: RefObject<HTMLElement>;
  duration?: number;
  delay?: number;
  reverse?: boolean;
  /** Draw the line dashed and without light: planned, not running yet. */
  idle?: boolean;
}) {
  const id = useId();
  const reduce = useReducedMotion();
  const [path, setPath] = useState("");
  const [box, setBox] = useState({ width: 0, height: 0 });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const update = () => {
      if (!fromRef.current || !toRef.current) return;
      const area = container.getBoundingClientRect();
      const a = fromRef.current.getBoundingClientRect();
      const b = toRef.current.getBoundingClientRect();
      // From the right edge of one box to the left edge of the next, so no line runs behind a label.
      const x1 = a.right - area.left;
      const y1 = a.top - area.top + a.height / 2;
      const x2 = b.left - area.left;
      const middle = (x1 + x2) / 2;
      const y2 = b.top - area.top + b.height / 2;
      setBox({ width: area.width, height: area.height });
      setPath(`M ${x1},${y1} C ${middle},${y1} ${middle},${y2} ${x2},${y2}`);
    };
    const observer = new ResizeObserver(update);
    observer.observe(container);
    update();
    return () => observer.disconnect();
  }, [containerRef, fromRef, toRef]);

  const run = reverse
    ? { x1: ["90%", "-10%"], x2: ["100%", "0%"], y1: ["0%", "0%"], y2: ["0%", "0%"] }
    : { x1: ["10%", "110%"], x2: ["0%", "100%"], y1: ["0%", "0%"], y2: ["0%", "0%"] };
  return (
    <svg className="fx-wire" aria-hidden="true" fill="none" width={box.width} height={box.height} viewBox={`0 0 ${box.width} ${box.height}`}>
      <path d={path} stroke="rgba(165, 243, 252, 0.22)" strokeWidth={1.5} strokeLinecap="round" strokeDasharray={idle ? "3 7" : undefined} />
      {reduce || idle ? null : <path d={path} stroke={`url(#${id})`} strokeWidth={2} strokeLinecap="round" />}
      <defs>
        <motion.linearGradient
          id={id}
          gradientUnits="userSpaceOnUse"
          initial={{ x1: "0%", x2: "0%", y1: "0%", y2: "0%" }}
          animate={reduce || idle ? undefined : run}
          transition={{ delay, duration, ease: [...EASE], repeat: Infinity }}
        >
          <stop stopColor="#00c2d7" stopOpacity="0" />
          <stop stopColor="#00c2d7" />
          <stop offset="32.5%" stopColor="#a5f3fc" />
          <stop offset="100%" stopColor="#a5f3fc" stopOpacity="0" />
        </motion.linearGradient>
      </defs>
    </svg>
  );
}
