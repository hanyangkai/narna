import { memo, useEffect, useState } from "react";
import { pictureNow, pictureUrl } from "./boardsApi";
import { FONT, roundRect, type Op } from "./draw";

function Picture({ op }: { op: Extract<Op, { k: "image" }> }) {
  const [url, setUrl] = useState(() => pictureNow(op.id) || "");
  useEffect(() => {
    let on = true;
    setUrl(pictureNow(op.id) || "");
    pictureUrl(op.id).then((found) => on && setUrl(found), () => undefined);
    return () => { on = false; };
  }, [op.id]);
  const clip = `inset(0 round ${op.radius}px)`;
  if (!url) return <path d={roundRect(op.x, op.y, op.w, op.h, op.radius)} fill="#8a979d" opacity={0.25} />;
  return <image href={url} x={op.x} y={op.y} width={op.w} height={op.h} preserveAspectRatio={op.fit === "cover" ? "xMidYMid slice" : "xMidYMid meet"} style={op.radius ? { clipPath: clip } : undefined}><title>{op.alt}</title></image>;
}

/** Paints the marks of draw.ts as SVG. */
export const Marks = memo(function Marks({ ops }: { ops: Op[] }) {
  return (
    <g fontFamily={FONT}>
      {ops.map((op, n) => {
        if (op.k === "image") return <Picture key={n} op={op} />;
        if (op.k === "text") return <text key={n} x={op.x} y={op.y} fontSize={op.size} fontWeight={op.bold ? 700 : 400} fontStyle={op.italic ? "italic" : undefined} textAnchor={op.anchor} fill={op.fill} xmlSpace="preserve">{op.s}</text>;
        return <path key={n} d={op.d} fill={op.fill || "none"} stroke={op.stroke} strokeWidth={op.stroke ? op.width : undefined} strokeDasharray={op.dash ? `${(op.width || 1) * 3} ${(op.width || 1) * 3}` : undefined} strokeLinejoin="round" strokeLinecap={op.dash ? "butt" : "round"} opacity={op.opacity} />;
      })}
    </g>
  );
});
