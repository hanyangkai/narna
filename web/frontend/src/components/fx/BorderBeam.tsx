// Adapted from Magic UI (https://github.com/magicuidesign/magicui). MIT, (c) Magic UI. See THIRD_PARTY_NOTICES.md.
import { motion, useReducedMotion, type MotionStyle } from "motion/react";
import "./fx.css";

/** A light that travels along the border of its (positioned) parent while work runs. */
export function BorderBeam({ size = 120, duration = 5, colorFrom = "#00c2d7", colorTo = "#0e7490", reverse = false }: {
  size?: number;
  duration?: number;
  colorFrom?: string;
  colorTo?: string;
  reverse?: boolean;
}) {
  if (useReducedMotion()) return null;
  return (
    <div className="fx-beam" aria-hidden="true">
      <motion.div
        style={{ width: size, offsetPath: `rect(0 auto auto 0 round ${size}px)`, "--beam-from": colorFrom, "--beam-to": colorTo } as MotionStyle}
        initial={{ offsetDistance: "0%" }}
        animate={{ offsetDistance: reverse ? ["100%", "0%"] : ["0%", "100%"] }}
        transition={{ repeat: Infinity, ease: "linear", duration }}
      />
    </div>
  );
}
