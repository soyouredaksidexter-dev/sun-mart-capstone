import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

/* Ikon garis dari prototipe (SVG inline, warna mengikuti teks). */
const IC = {
  dash: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  cart: '<circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/>',
  pkg: '<path d="M21 8l-9-5-9 5v8l9 5 9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
  dl: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
  clip: '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
  hist: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 16v-4M12 16V8M17 16v-7"/>',
  trend: '<path d="M22 7l-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
  warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  ok: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M9.9 4.2A10.5 10.5 0 0 1 12 4c6.5 0 10 8 10 8a17.6 17.6 0 0 1-2.2 3.2M6.6 6.6C3.7 8.4 2 12 2 12s3.5 8 10 8a10 10 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="m2 2 20 20"/>',
  cash: '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/>',
  qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M17 20h4v-3"/>',
  back: '<path d="m15 18-6-6 6-6"/>',
  print: '<path d="M6 9V2h12v7"/><rect x="6" y="14" width="12" height="8" rx="1"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  ul: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  sync: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 12A9 9 0 0 1 18.5 5.8L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 8v8M10 8v8M13 8v8M17 8v8"/>',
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

export function Head({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return (
    <div className="head">
      <div>
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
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
        <div style={{ font: "700 30px 'Plus Jakarta Sans', Inter, sans-serif" }}>{p.value}</div>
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

/* ---------------------------------------------------------------- pencarian & halaman */

/** Nilai yang baru berubah setelah pengguna berhenti mengetik (hemat request ke server). */
export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (total <= size) return <div className="sub" style={{ margin: 0 }}>{total.toLocaleString("id-ID")} data</div>;
  return (
    <div style={{ display: "flex", gap: 12, alignItems: "center", justifyContent: "flex-end", flexWrap: "wrap" }}>
      <span className="sub" style={{ margin: 0 }}>
        Halaman {page} dari {pages.toLocaleString("id-ID")} ({total.toLocaleString("id-ID")} data)
      </span>
      <button className="btn" disabled={page <= 1} onClick={() => onPage(page - 1)}>Sebelumnya</button>
      <button className="btn" disabled={page >= pages} onClick={() => onPage(page + 1)}>Berikutnya</button>
    </div>
  );
}

/** Pilihan kategori: chip bila sedikit (seperti prototipe), dropdown bila banyak. */
export function CategoryPicker({ cats, value, onChange }: { cats: string[]; value: string; onChange: (c: string) => void }) {
  if (cats.length <= 12)
    return (
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {["Semua", ...cats].map((c) => (
          <button key={c} className={`chip ${c === value ? "cg" : "cn"}`} onClick={() => onChange(c)}>{c}</button>
        ))}
      </div>
    );
  return (
    <select className="in" style={{ width: "auto", minWidth: 200 }} aria-label="Kategori" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="Semua">Semua kategori ({cats.length})</option>
      {cats.map((c) => <option key={c} value={c}>{c}</option>)}
    </select>
  );
}
