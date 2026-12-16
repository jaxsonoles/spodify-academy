import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Mic, Play, UserRound } from "lucide-react";
import { gradeColor } from "../lib/color";

export function Art({ src, alt = "", className = "art", size }: { src: string | null | undefined; alt?: string; className?: string; size?: number }) {
  const [broken, setBroken] = useState(false);
  const style = size ? { width: size, height: size } : undefined;
  if (!src || broken)
    return (
      <div className={`${className} art-fallback`} style={style} aria-hidden>
        <Mic size={size ? Math.max(16, size / 3) : 32} />
      </div>
    );
  return <img className={className} src={src} alt={alt} style={style} loading="lazy" onError={() => setBroken(true)} />;
}

export function Grade({ grade, size }: { grade: string | null | undefined; size?: "lg" | "xl" }) {
  if (!grade) return null;
  return (
    <span className={`grade ${size ?? ""}`} style={{ "--grade-c": gradeColor(grade) } as CSSProperties} aria-label={`Grade ${grade}`}>
      {grade}
    </span>
  );
}

export function PlayButton({
  onClick, label, size, busy, disabled, icon, className = "",
}: { onClick?: (e: React.MouseEvent) => void; label: string; size?: "sm" | "lg"; busy?: boolean; disabled?: boolean; icon?: ReactNode; className?: string }) {
  const px = size === "lg" ? 28 : size === "sm" ? 20 : 24;
  return (
    <button className={`play-btn ${size ?? ""} ${className}`} onClick={onClick} aria-label={label} title={label} disabled={disabled || busy}>
      {busy ? <span className="spinner" /> : icon ?? <Play size={px} className="fill" style={{ marginLeft: 2 }} />}
    </button>
  );
}

export function Skel({ w, h, round, className = "", style }: { w?: number | string; h?: number | string; round?: boolean; className?: string; style?: CSSProperties }) {
  return <div className={`skel ${round ? "round" : ""} ${className}`} style={{ width: w, height: h, ...style }} />;
}

export function ShelfSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className="shelf">
      {Array.from({ length: count }).map((_, i) => (
        <div className="card" key={i}>
          <Skel className="art" style={{ boxShadow: "none" }} />
          <Skel className="text" w="85%" />
          <Skel className="text" w="55%" />
        </div>
      ))}
    </div>
  );
}

export function ListSkeleton({ count = 5 }: { count?: number }) {
  return (
    <div className="list">
      {Array.from({ length: count }).map((_, i) => (
        <div className="list-row" key={i}>
          <Skel w={56} h={56} />
          <div className="body stack" style={{ gap: 8 }}>
            <Skel className="text" w="60%" />
            <Skel className="text" w="35%" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function HeaderSkeleton() {
  return (
    <div className="hero" style={{ "--hero": "#2a2a2a" } as CSSProperties}>
      <div className="hero-inner">
        <Skel className="hero-art" style={{ boxShadow: "none" }} />
        <div className="hero-text stack" style={{ gap: 12 }}>
          <Skel className="text" w={90} />
          <Skel h={36} w="80%" />
          <Skel className="text" w="45%" />
        </div>
      </div>
    </div>
  );
}

/** Circular progress ring. value 0–100. */
export function Ring({ value, size = 64, stroke = 6, color = "var(--green)", children }: { value: number; size?: number; stroke?: number; color?: string; children?: ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const [v, setV] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setV(Math.max(0, Math.min(100, value))));
    return () => cancelAnimationFrame(id);
  }, [value]);
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size}>
        <circle className="ring-track" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} />
        <circle
          className="ring-fill" cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)}
        />
      </svg>
      <div className="ring-label">{children}</div>
    </div>
  );
}

/** Animated number count-up (ease-out). */
export function CountUp({ to, duration = 1200, suffix = "" }: { to: number; duration?: number; suffix?: string }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    let raf = 0;
    const start = performance.now();
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / duration);
      setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to, duration]);
  return (
    <>
      {n}
      {suffix}
    </>
  );
}

/** Inline SVG sparkline of scores (0–100). */
export function Sparkline({ points, height = 64, color = "var(--green)" }: { points: number[]; height?: number; color?: string }) {
  const W = 300;
  const H = height;
  const id = useRef(`sg${Math.random().toString(36).slice(2, 8)}`).current;
  if (points.length === 0) return <div className="muted small">No scores yet</div>;
  const pts = points.length === 1 ? [points[0], points[0]] : points;
  const min = Math.max(0, Math.min(...pts) - 10);
  const max = Math.min(100, Math.max(...pts) + 5);
  const x = (i: number) => (i / (pts.length - 1)) * (W - 8) + 4;
  const y = (v: number) => H - 6 - ((v - min) / Math.max(1, max - min)) * (H - 12);
  const line = pts.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${line} L${x(pts.length - 1)},${H} L${x(0)},${H} Z`;
  const last = pts[pts.length - 1];
  if (points.length === 1)
    // One score isn't a trend: a dotted guide at that level, the dot, and a nudge.
    return (
      <div className="spark" style={{ position: "relative", height: H }} role="img" aria-label={`One score so far: ${Math.round(last)}%`}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} preserveAspectRatio="none" aria-hidden>
          <line x1={4} x2={W - 4} y1={y(last)} y2={y(last)} stroke={color} strokeOpacity={0.45} strokeWidth={2} strokeDasharray="2 6" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>
        <span aria-hidden style={{ position: "absolute", right: 0, top: y(last), width: 10, height: 10, marginTop: -5, borderRadius: "50%", background: color, boxShadow: "0 0 0 3px rgba(0,0,0,.35)" }} />
        <span className="muted small" style={{ position: "absolute", left: 0, bottom: 0 }}>One score so far. Retake it later to see a trend.</span>
      </div>
    );
  return (
    <div className="spark" style={{ position: "relative", height: H }}>
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} preserveAspectRatio="none" role="img" aria-label={`Score history, latest ${points[points.length - 1]}%`}>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.35" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
      {points.length > 1 && (
        <span
          aria-hidden
          style={{ position: "absolute", left: `${(x(pts.length - 1) / W) * 100}%`, top: y(last), width: 10, height: 10, marginLeft: -5, marginTop: -5, borderRadius: "50%", background: color, boxShadow: "0 0 0 3px rgba(0,0,0,.35)" }}
        />
      )}
    </div>
  );
}

export function Modal({ open, onClose, title, sub, children, actions }: { open: boolean; onClose: () => void; title?: ReactNode; sub?: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined}>
        <div className="sheet-grip" />
        {title && <div className="sheet-title">{title}</div>}
        {sub && <div className="sheet-sub">{sub}</div>}
        {children}
        {actions && <div className="sheet-actions">{actions}</div>}
      </div>
    </div>,
    document.body,
  );
}

export function Confirm({ open, title, sub, confirmLabel = "Confirm", danger, onConfirm, onClose }: { open: boolean; title: string; sub?: string; confirmLabel?: string; danger?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      sub={sub}
      actions={
        <>
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className={`btn ${danger ? "btn-danger" : "btn-primary"}`} onClick={onConfirm} autoFocus>{confirmLabel}</button>
        </>
      }
    />
  );
}

export function Empty({ icon, title, children, actions }: { icon: ReactNode; title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="empty">
      <div className="e-icon">{icon}</div>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" aria-label={label} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span />
    </label>
  );
}

export function Segmented<T extends string | number>({ options, value, onChange, full, label }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; full?: boolean; label: string }) {
  return (
    <div className={`segmented ${full ? "full" : ""}`} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} role="radio" aria-checked={o.value === value} className={o.value === value ? "on" : ""} onClick={() => onChange(o.value)} type="button">
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Avatar({ name, image, size }: { name?: string | null; image?: string | null; size?: "xl" }) {
  const initial = name?.trim()[0];
  return (
    <span className={`avatar ${size ?? ""}`}>
      {image ? <img src={image} alt="" /> : initial ? initial.toUpperCase() : <UserRound className="avatar-icon" strokeWidth={2.4} />}
    </span>
  );
}

/** 12-week activity heatmap, columns are weeks (oldest left), rows Sun–Sat. */
export function Heatmap({ days }: { days: { date: string; answers: number }[] }) {
  const max = Math.max(1, ...days.map((d) => d.answers));
  const level = (n: number) => (n === 0 ? 0 : n < max * 0.25 ? 1 : n < max * 0.5 ? 2 : n < max * 0.75 ? 3 : 4);
  const first = days.length ? new Date(days[0].date + "T12:00:00").getDay() : 0;
  const cells: ({ date: string; answers: number } | null)[] = [...Array(first).fill(null), ...days];
  const weeks = Math.ceil(cells.length / 7);
  const C = 12, G = 3;
  return (
    <svg className="heatmap" viewBox={`0 0 ${weeks * (C + G) - G} ${7 * (C + G) - G}`} role="img" aria-label="Answers per day over the last 12 weeks">
      {cells.map((d, i) =>
        d ? (
          <rect key={i} className={`hm-cell l${level(d.answers)}`} x={Math.floor(i / 7) * (C + G)} y={(i % 7) * (C + G)} width={C} height={C} rx={2.5}>
            <title>{`${d.date}: ${d.answers} answers`}</title>
          </rect>
        ) : null,
      )}
    </svg>
  );
}
