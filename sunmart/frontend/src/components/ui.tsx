import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";

/* Ikon garis dari prototipe (SVG inline, warna mengikuti teks). */
const IC = {
  dash: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  cart: '<circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/>',
  pkg: '<path d="M21 8l-9-5-9 5v8l9 5 9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
  dl: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
  clip: '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
  hist: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  trend: '<path d="M22 7l-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
  warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  ok: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
} as const;
export type IconName = keyof typeof IC;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flex: "none" }}
      dangerouslySetInnerHTML={{ __html: IC[name] }}
    />
  );
}

export function Bubble({ name, bg, fg }: { name: IconName; bg: string; fg: string }) {
  return (
    <span className="bub" style={{ background: bg, color: fg }}>
      <Icon name={name} size={22} />
    </span>
  );
}

export type Tone = "r" | "a" | "g" | "n";
export function Chip({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`chip c${tone}`}>{children}</span>;
}

export function Head({ title, sub, actions }: { title: string; sub: string; actions?: ReactNode }) {
  return (
    <div className="head">
      <div>
        <h1>{title}</h1>
        <div className="sub">{sub}</div>
      </div>
      {actions && <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>{actions}</div>}
    </div>
  );
}

export function Tile(p: { icon: IconName; bg: string; fg: string; label: string; value: ReactNode }) {
  return (
    <div className="card" style={{ display: "flex", gap: 16, alignItems: "center", padding: 20 }}>
      <Bubble name={p.icon} bg={p.bg} fg={p.fg} />
      <div>
        <div className="sub" style={{ margin: 0 }}>
          {p.label}
        </div>
        <div style={{ font: "700 30px 'Plus Jakarta Sans'" }}>{p.value}</div>
      </div>
    </div>
  );
}

export function Bar({ pct, color }: { pct: number; color: string }) {
  return (
    <div className="bar" style={{ flex: 1 }}>
      <i style={{ width: `${Math.max(0, Math.min(100, pct))}%`, background: color }} />
    </div>
  );
}

export function Loading({ what = "data" }: { what?: string }) {
  return <div className="sub">Memuat {what}...</div>;
}

export function ErrorBox({ error }: { error: unknown }) {
  return <div className="err-box">{error instanceof Error ? error.message : "Terjadi kesalahan."}</div>;
}

/* ---------------------------------------------------------------- toast */

type ToastFn = (msg: string, kind?: "ok" | "err") => void;
const ToastCtx = createContext<ToastFn>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [t, setT] = useState<{ msg: string; kind: "ok" | "err" } | null>(null);
  const timer = useRef<number>();
  const show = useCallback<ToastFn>((msg, kind = "ok") => {
    setT({ msg, kind });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setT(null), kind === "err" ? 4500 : 2600);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {t && (
        <div className={`toast${t.kind === "err" ? " err" : ""}`} role="status">
          {t.msg}
        </div>
      )}
    </ToastCtx.Provider>
  );
}

export const useToast = (): ToastFn => useContext(ToastCtx);
