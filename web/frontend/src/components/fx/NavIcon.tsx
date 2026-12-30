// Icon motion adapted from Animate UI (https://github.com/imskyleen/animate-ui). MIT + Commons Clause, (c) Elliot Sutton. See THIRD_PARTY_NOTICES.md.
import type { ReactNode } from "react";
import { motion, type Variants } from "motion/react";

export type NavIconName = "chat" | "runs" | "agents" | "shop" | "settings" | "signout";

const spin: Variants = { rest: { rotate: 0 }, play: { rotate: [0, 90, 180], transition: { duration: 1.25, ease: "easeInOut" } } };
const wiggle: Variants = { rest: { rotate: 0 }, play: { rotate: [0, 8, -8, 2, 0], transition: { duration: 0.8, ease: "easeInOut", times: [0, 0.4, 0.6, 0.8, 1] } } };
const draw: Variants = { rest: { pathLength: 1, opacity: 1 }, play: { pathLength: [0, 1], opacity: [0, 1], transition: { duration: 0.8, ease: "easeInOut", opacity: { duration: 0.01 } } } };
const bob = (by: number, delay = 0): Variants => ({ rest: { y: 0 }, play: { y: [0, by, -2, 0], transition: { duration: 0.6, ease: "easeInOut", delay } } });
const squash: Variants = { rest: { scaleY: 1 }, play: { scaleY: [1, 1.05, 0.95, 1], transition: { duration: 0.6, ease: "easeInOut" } } };
const lift: Variants = { rest: { y: 0 }, play: { y: [0, -1.4, 0], transition: { duration: 0.6, ease: "easeInOut" } } };
const leave: Variants = { rest: { x: 0 }, play: { x: [0, 3, 0], transition: { duration: 0.5, ease: "easeInOut" } } };

const SHAPES: Record<NavIconName, ReactNode> = {
  chat: <motion.path variants={wiggle} style={{ transformOrigin: "bottom left" }} d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />,
  runs: <motion.path variants={draw} d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2" />,
  agents: (
    <>
      <motion.path variants={bob(2, 0.1)} d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <motion.path variants={bob(4)} d="M16 3.128a4 4 0 0 1 0 7.744" />
      <motion.path variants={bob(2)} d="M22 21v-2a4 4 0 0 0-3-3.87" />
      <motion.circle variants={bob(4, 0.1)} cx={9} cy={7} r={4} />
    </>
  ),
  shop: (
    <motion.g variants={squash} style={{ transformOrigin: "50% 100%" }}>
      <path d="M3.4 5.467a2 2 0 0 0-.4 1.2V20a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6.667a2 2 0 0 0-.4-1.2l-2-2.667A2 2 0 0 0 17 2H7a2 2 0 0 0-1.6.8z" />
      <path d="M3.103 6.034h17.794" />
      <motion.path variants={lift} d="M16 10a4 4 0 0 1-8 0" />
    </motion.g>
  ),
  settings: (
    <motion.g variants={spin} style={{ transformOrigin: "50% 50%" }}>
      <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
      <circle cx={12} cy={12} r={3} />
    </motion.g>
  ),
  signout: (
    <>
      <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
      <motion.path variants={leave} d="m16 17 5-5-5-5M21 12H9" />
    </>
  ),
};

/** Plays when a motion parent switches to "play", for example with whileHover="play". */
export function NavIcon({ name }: { name: NavIconName }) {
  return (
    <svg className="app-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  );
}
