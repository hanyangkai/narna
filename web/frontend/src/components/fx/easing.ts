import bezier from "bezier-easing";
import { useEffect, useRef, useState } from "react";

/** The one curve of the interface: quick start, soft landing. Motion takes the four numbers, scripts take the function. */
export const EASE = [0.22, 1, 0.36, 1] as const;
export const ease = bezier(...EASE);

export const SPRING = { type: "spring", stiffness: 420, damping: 36 } as const;

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

/** Moves from the last value to the new one along the shared curve. For drawings that CSS cannot transition, such as a conic gradient. */
export function useEased(target: number, durationMs = 900): number {
  const [value, setValue] = useState(() => (prefersReducedMotion() ? target : 0));
  const current = useRef(value);
  useEffect(() => {
    const from = current.current;
    if (from === target) return;
    const set = (next: number) => {
      current.current = next;
      setValue(next);
    };
    if (prefersReducedMotion()) {
      set(target);
      return;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const part = Math.min(1, Math.max(0, (now - start) / durationMs));
      set(part === 1 ? target : from + (target - from) * ease(part));
      if (part < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, durationMs]);
  return value;
}

/** Scrolls to the end of a list along the shared curve. It gives way as soon as the person scrolls. */
export function scrollToEnd(node: HTMLElement, durationMs = 420): void {
  const from = node.scrollTop;
  const distance = node.scrollHeight - node.clientHeight - from;
  if (distance <= 0) return;
  if (prefersReducedMotion()) {
    node.scrollTop = node.scrollHeight;
    return;
  }
  let stopped = false;
  const stop = () => { stopped = true; };
  node.addEventListener("wheel", stop, { once: true, passive: true });
  node.addEventListener("touchstart", stop, { once: true, passive: true });
  const start = performance.now();
  const tick = (now: number) => {
    const part = Math.min(1, Math.max(0, (now - start) / durationMs));
    if (!stopped) node.scrollTop = from + (node.scrollHeight - node.clientHeight - from) * ease(part);
    if (!stopped && part < 1) {
      requestAnimationFrame(tick);
      return;
    }
    node.removeEventListener("wheel", stop);
    node.removeEventListener("touchstart", stop);
  };
  requestAnimationFrame(tick);
}
