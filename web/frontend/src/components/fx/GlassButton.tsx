import LiquidGlass from "liquid-glass-react";
import "./fx.css";

/** A floating round button that bends the page behind it. Chrome shows the refraction; Safari and Firefox show frosted glass. */
export default function GlassButton({ label, onClick, light, large, children }: { label: string; onClick: () => void; light: boolean; large?: boolean; children: React.ReactNode }) {
  return (
    <div className={`fx-glass${large ? " is-large" : ""}`}>
      <LiquidGlass displacementScale={42} blurAmount={0.03} saturation={150} aberrationIntensity={1.4} elasticity={0.22} cornerRadius={999} padding="0" overLight={false} style={{ position: "absolute", top: "50%", left: "50%" }}>
        <button type="button" className={light ? "is-light" : undefined} aria-label={label} title={label} onClick={onClick}>{children}</button>
      </LiquidGlass>
    </div>
  );
}
