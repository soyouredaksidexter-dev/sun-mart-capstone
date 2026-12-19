import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ErrorBox, Loading } from "../components/ui";
import { api, qs } from "../lib/api";
import { rp } from "../lib/format";
import type { Analytics, MonthRow } from "../lib/types";

/* Analisis penjualan untuk pemilik (ide tim Data Science).
   Semua angka dihitung backend langsung dari database, jadi ikut berubah setiap ada transaksi. */

const BLN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
  "Oktober", "November", "Desember"];
const nowMonth = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Jakarta" }).slice(0, 7);
const longName = (m: string) => `${BULAN[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
const shortName = (m: string) => BLN[+m.slice(5, 7) - 1];
const num = (n: number) => Math.round(n).toLocaleString("id-ID");
/** Rupiah ringkas untuk sumbu dan kartu: 1,41 M / 350 jt */
function rpShort(n: number): string {
  if (Math.abs(n) >= 1e9) return `Rp ${(n / 1e9).toLocaleString("id-ID", { maximumFractionDigits: 2 })} M`;
  if (Math.abs(n) >= 1e6) return `Rp ${(n / 1e6).toLocaleString("id-ID", { maximumFractionDigits: 1 })} jt`;
  return rp(n);
}

type Metric = "units" | "transactions" | "revenue";
const METRIC: Record<Metric, { label: string; fmt: (n: number) => string; axis: (n: number) => string }> = {
  units: { label: "Unit terjual", fmt: num, axis: num },
  transactions: { label: "Transaksi", fmt: num, axis: num },
  revenue: { label: "Omzet", fmt: rp, axis: rpShort },
};
const val = (r: MonthRow, m: Metric) => (m === "revenue" ? Number(r.revenue) : r[m]);

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Skala sumbu y yang "rapi": 4 garis bantu, tidak mulai dari nol (perubahan bulanan kecil). */
function niceScale(lo: number, hi: number) {
  const pad = (hi - lo || hi || 1) * 0.15;
  const raw = (hi - lo + 2 * pad) / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * p).find((s) => s >= raw) ?? raw;
  const min = Math.max(0, Math.floor((lo - pad) / step) * step);
  const max = Math.ceil((hi + pad) / step) * step;
  const ticks: number[] = [];
  for (let t = min; t <= max + step / 2; t += step) ticks.push(t);
  return { min, max, ticks };
}

function Delta({ cur, prev }: { cur: number; prev?: number }) {
  if (prev === undefined || prev === 0) return <span className="sub" style={{ fontSize: 12 }}>—</span>;
  const pct = ((cur - prev) / prev) * 100;
  const up = pct >= 0;
  return (
    <span className="mono" style={{ fontSize: 12, fontWeight: 600, color: up ? "var(--gt)" : "var(--rf)" }}>
      {up ? "▲" : "▼"} {Math.abs(pct).toLocaleString("id-ID", { maximumFractionDigits: 1 })}%
    </span>
  );
}

function Kpi({ label, value, hint, cur, prev }: { label: string; value: string; hint: string; cur: number; prev?: number }) {
  return (
    <div className="card" style={{ padding: 20 }}>
      <div className="sub" style={{ margin: 0, fontSize: 13 }}>{label}</div>
      <div style={{ font: "700 26px 'Plus Jakarta Sans', Inter, sans-serif", margin: "6px 0 4px", whiteSpace: "nowrap" }}>{value}</div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <Delta cur={cur} prev={prev} /><span className="sub" style={{ margin: 0, fontSize: 12 }}>{hint}</span>
      </div>
    </div>
  );
}

function TrendChart({ months, metric, selected, running }: {
  months: MonthRow[]; metric: Metric; selected: string | null; running: string | null;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const H = 260, L = metric === "revenue" ? 76 : 56, R = 16, T = 24, B = 32;
  const vals = months.map((m) => val(m, metric));
  // Bulan berjalan (belum penuh) tidak ikut menentukan skala supaya grafik tidak "jatuh".
  const full = months.map((m, i) => (m.month === running ? null : vals[i])).filter((v): v is number => v !== null);
  const s = niceScale(Math.min(...(full.length ? full : vals)), Math.max(...(full.length ? full : vals)));
  const x = (i: number) => L + (months.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (months.length - 1));
  const y = (v: number) => T + (1 - (Math.max(s.min, v) - s.min) / (s.max - s.min)) * (H - T - B);
  const ri = months.findIndex((m) => m.month === running);
  const solid = months.slice(0, ri >= 0 ? ri : months.length);
  const path = solid.map((_, i) => `${i ? "L" : "M"}${x(i)},${y(vals[i])}`).join("");
  const area = solid.length > 1 ? `${path}L${x(solid.length - 1)},${H - B}L${x(0)},${H - B}Z` : "";
  const hi = hover ?? months.findIndex((m) => m.month === selected);
  const step = months.length > 1 ? (W - L - R) / (months.length - 1) : W;

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg width={W} height={H} role="img" aria-label={`Grafik ${METRIC[metric].label} per bulan`} style={{ display: "block" }}
        onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id="an-area" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--gt)" stopOpacity=".18" /><stop offset="1" stopColor="var(--gt)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {s.ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--bd)" />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--mu)">{METRIC[metric].axis(t)}</text>
          </g>
        ))}
        {months.map((m, i) => (
          <text key={m.month} x={x(i)} y={H - 10} textAnchor="middle" fontSize="12" fill={i === hi ? "var(--tx)" : "var(--mu)"}
            fontWeight={i === hi ? 700 : 400}>{shortName(m.month)}</text>
        ))}
        {area && <path d={area} fill="url(#an-area)" />}
        <path d={path} fill="none" stroke="var(--gt)" strokeWidth="2" strokeLinejoin="round" />
        {ri > 0 && (
          <line x1={x(ri - 1)} y1={y(vals[ri - 1])} x2={x(ri)} y2={y(vals[ri])} stroke="var(--gt)" strokeWidth="2" strokeDasharray="4 4" />
        )}
        {hi >= 0 && <line x1={x(hi)} x2={x(hi)} y1={T} y2={H - B} stroke="var(--mu)" strokeOpacity=".4" />}
        {months.map((m, i) => (
          <circle key={m.month} cx={x(i)} cy={y(vals[i])} r={i === hi ? 6 : 4}
            fill={m.month === running ? "var(--card)" : "var(--gt)"} stroke={i === hi || m.month === running ? "var(--gt)" : "var(--card)"} strokeWidth="2" />
        ))}
        {hi >= 0 && (
          <text x={x(hi)} y={y(vals[hi]) - 12} textAnchor="middle" fontSize="12" fontWeight="700" fill="var(--tx)">
            {METRIC[metric].axis(vals[hi])}
          </text>
        )}
        {/* area sentuh per bulan, lebih lebar dari titiknya */}
        {months.map((m, i) => (
          <rect key={m.month} x={x(i) - step / 2} y={T} width={step} height={H - T - B + 20} fill="transparent"
            onMouseEnter={() => setHover(i)} onTouchStart={() => setHover(i)} />
        ))}
      </svg>
      {hover !== null && (
        <div className="an-tip" style={{ left: Math.min(Math.max(x(hover), 90), W - 90), top: Math.max(0, y(vals[hover]) - 86) }}>
          <b>{longName(months[hover].month)}{months[hover].month === running ? " (berjalan)" : ""}</b>
          <div>Unit terjual: {num(months[hover].units)}</div>
          <div>Transaksi: {num(months[hover].transactions)}</div>
          <div>Omzet: {rp(months[hover].revenue)}</div>
        </div>
      )}
    </div>
  );
}

/** Bagian analisis penjualan di Dashboard (khusus pemilik). */
export function SalesAnalytics() {
  const [month, setMonth] = useState<string | null>(null);
  const [metric, setMetric] = useState<Metric>("units");
  const [table, setTable] = useState(false);
  const q = useQuery({
    queryKey: ["analytics", month],
    queryFn: () => api<Analytics>(`/reports/analytics${qs({ month })}`),
    placeholderData: (p) => p,
  });
  if (q.isLoading) return <Loading what="analisis penjualan" />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data;
  const running = d.months.some((m) => m.month === nowMonth()) ? nowMonth() : null;
  const sel = d.month;
  const c = d.current, p = d.previous ?? undefined;
  const maxUnits = Math.max(1, ...d.top_products.map((t) => t.units));
  const maxAdj = Math.max(1, ...d.top_adjusted.map((t) => t.total));
  const totalUnits = c?.units ?? 0;

  return (
    <>
      <div className="an-head" style={{ marginBottom: 0, alignItems: "center" }}>
        <div className="sub" style={{ margin: 0 }}>Penjualan dan pergerakan stok per bulan, dihitung langsung dari data transaksi toko.</div>
        <select className="in" style={{ width: "auto", minWidth: 200 }} aria-label="Pilih bulan" value={sel ?? ""}
          onChange={(e) => setMonth(e.target.value)}>
          {[...d.months].reverse().map((m) => (
            <option key={m.month} value={m.month}>{longName(m.month)}{m.month === running ? " (berjalan)" : ""}</option>
          ))}
        </select>
      </div>

      {!c ? <div className="card">Belum ada data penjualan.</div> : (
        <>
          <div className="g4">
            <Kpi label="Omzet" value={rpShort(Number(c.revenue))} cur={Number(c.revenue)} prev={p && Number(p.revenue)}
              hint={p ? `vs ${longName(p.month)}` : "bulan pertama"} />
            <Kpi label="Unit terjual" value={num(c.units)} cur={c.units} prev={p?.units} hint="satuan terkecil" />
            <Kpi label="Transaksi" value={num(c.transactions)} cur={c.transactions} prev={p?.transactions}
              hint={`rata-rata ${rpShort(Number(c.revenue) / Math.max(1, c.transactions))}/struk`} />
            <Kpi label="Jenis produk terjual" value={num(c.products_sold)} cur={c.products_sold} prev={p?.products_sold}
              hint={`${num(d.adjustments_in_month)} penyesuaian stok`} />
          </div>

          <div className="card">
            <div className="an-head">
              <div>
                <h2 style={{ fontSize: 18 }}>Tren penjualan bulanan</h2>
                <div className="sub">{METRIC[metric].label} per bulan{running ? ". Titik putus-putus = bulan berjalan, belum penuh" : ""}. Arahkan kursor ke titik untuk detail.</div>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {(Object.keys(METRIC) as Metric[]).map((k) => (
                  <button key={k} className={`chip ${k === metric ? "cg" : "cn"}`} onClick={() => setMetric(k)}>{METRIC[k].label}</button>
                ))}
                <button className="chip cn" onClick={() => setTable(!table)}>{table ? "Lihat grafik" : "Lihat tabel"}</button>
              </div>
            </div>
            {table ? (
              <table>
                <thead><tr><th>BULAN</th><th className="r">UNIT TERJUAL</th><th className="r">TRANSAKSI</th><th className="r">OMZET</th><th className="r">JENIS PRODUK</th></tr></thead>
                <tbody>{d.months.map((m) => (
                  <tr key={m.month} style={m.month === sel ? { background: "var(--gb)" } : undefined}>
                    <td><b>{longName(m.month)}</b>{m.month === running ? " (berjalan)" : ""}</td>
                    <td className="r mono">{num(m.units)}</td><td className="r mono">{num(m.transactions)}</td>
                    <td className="r mono">{rp(m.revenue)}</td><td className="r mono">{num(m.products_sold)}</td>
                  </tr>
                ))}</tbody>
              </table>
            ) : <TrendChart months={d.months} metric={metric} selected={sel} running={running} />}
          </div>

          <div className="g2">
            <div className="card">
              <h2 style={{ fontSize: 18 }}>10 produk paling laku</h2>
              <div className="sub" style={{ marginBottom: 16 }}>{sel && longName(sel)}, menurut unit terjual.</div>
              {d.top_products.map((t, i) => (
                <div key={t.product_id} className="an-row">
                  <span className="an-rank mono">{i + 1}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="an-name" title={t.name}>{t.name}</div>
                    <div className="an-bar"><i style={{ width: `${(t.units / maxUnits) * 100}%` }} /></div>
                  </div>
                  <div style={{ textAlign: "right", minWidth: 92 }}>
                    <div className="mono" style={{ fontWeight: 700 }}>{num(t.units)}</div>
                    <div className="sub" style={{ margin: 0, fontSize: 12 }}>{rpShort(Number(t.revenue))}</div>
                  </div>
                </div>
              ))}
              {!d.top_products.length && <div className="sub">Belum ada penjualan di bulan ini.</div>}
              {totalUnits > 0 && d.top_products.length > 0 && (
                <div className="sub" style={{ marginTop: 12, fontSize: 12 }}>
                  10 produk ini = {(d.top_products.reduce((a, t) => a + t.units, 0) / totalUnits * 100).toLocaleString("id-ID", { maximumFractionDigits: 1 })}% dari semua unit terjual bulan ini.
                </div>
              )}
            </div>

            <div className="card">
              <h2 style={{ fontSize: 18 }}>10 produk paling sering disesuaikan</h2>
              <div className="sub" style={{ marginBottom: 10 }}>
                Selisih stock opname dan barang keluar non-penjualan (rusak, expired, grosir, dipakai sendiri){d.adjusted_period ? `, ${d.adjusted_period}` : ""}.
                Sering muncul di sini = stoknya perlu lebih sering dicek.
              </div>
              <div style={{ display: "flex", gap: 16, marginBottom: 12, fontSize: 13 }}>
                <span className="an-key"><i style={{ background: "var(--s1)" }} />Stock opname</span>
                <span className="an-key"><i style={{ background: "var(--s2)" }} />Barang keluar</span>
              </div>
              {d.top_adjusted.map((t, i) => (
                <div key={t.product_id} className="an-row">
                  <span className="an-rank mono">{i + 1}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="an-name" title={t.name}>{t.name}</div>
                    <div className="an-bar an-stack" title={`Stock opname ${t.opname}x, barang keluar ${t.goods_out}x`}>
                      {t.opname > 0 && <i style={{ width: `${(t.opname / maxAdj) * 100}%`, background: "var(--s1)" }} />}
                      {t.goods_out > 0 && <i style={{ width: `${(t.goods_out / maxAdj) * 100}%`, background: "var(--s2)" }} />}
                    </div>
                  </div>
                  <div style={{ textAlign: "right", minWidth: 92 }}>
                    <div className="mono" style={{ fontWeight: 700 }}>{t.total}x</div>
                    <div className="sub" style={{ margin: 0, fontSize: 12 }}>{t.opname} opname · {t.goods_out} keluar</div>
                  </div>
                </div>
              ))}
              {!d.top_adjusted.length && <div className="sub">Belum ada penyesuaian stok.</div>}
            </div>
          </div>
        </>
      )}
    </>
  );
}
