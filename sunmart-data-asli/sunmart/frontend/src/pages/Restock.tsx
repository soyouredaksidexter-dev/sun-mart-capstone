import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Bar, Chip, ErrorBox, Head, Loading, Pager, Tile, type Tone } from "../components/ui";
import { api, qs } from "../lib/api";
import { wib } from "../lib/format";
import type { Priority, RecommendationPage } from "../lib/types";

export const prioTone = (p: Priority): Tone => (p === "Kritis" ? "r" : p === "Aman" ? "g" : "a");
const COLOR: Record<Priority, string> = { Kritis: "#EF4444", "Segera restock": "#F59E0B", Aman: "#22C55E" };
const FILTERS: ("Semua" | Priority)[] = ["Semua", "Kritis", "Segera restock", "Aman"];

export function Restock() {
  const [filt, setFilt] = useState<"Semua" | Priority>("Semua");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["restock", filt, page],
    queryFn: () => api<RecommendationPage>(`/restock-recommendations${qs({ priority: filt === "Semua" ? null : filt, page, size: 50 })}`),
    placeholderData: keepPreviousData,
  });
  if (q.isLoading) return <Loading what="rekomendasi" />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data;
  const a = d.assumptions;
  const rows = d.items;

  return (
    <>
      <Head
        title="Rekomendasi restock"
        sub={`Dari rata-rata penjualan ${a.forecast_window_days} hari terakhir dibanding stok terkini dan batas minimum. Asumsi: Kritis ≤ ${a.priority_critical_days} hari, segera ≤ ${a.priority_soon_days} hari, usulan beli untuk ${a.restock_cover_days} hari.${a.sales_data_until ? ` Data penjualan sampai ${wib(a.sales_data_until)}.` : ""}`}
      />
      <div className="g3">
        <Tile icon="warn" bg="#FEE2E2" fg="#991B1B" label="Kritis" value={d.counts.Kritis} />
        <Tile icon="trend" bg="#FEF3C7" fg="#92400E" label="Segera restock" value={d.counts["Segera restock"]} />
        <Tile icon="ok" bg="#DCFCE7" fg="#166534" label="Aman" value={d.counts.Aman} />
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {FILTERS.map((x) => (
          <button key={x} className={`chip ${x === filt ? "cg" : "cn"}`} onClick={() => { setFilt(x); setPage(1); }}>{x}</button>
        ))}
      </div>
      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead><tr><th>PRIORITAS</th><th>PRODUK</th><th>SISA STOK</th><th className="r">STOK</th><th className="r">JUAL/HARI</th><th className="r">USULAN BELI</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.product_id}>
                <td><Chip tone={prioTone(r.priority)}>{r.priority}</Chip></td>
                <td>
                  <b>{r.name}</b>
                  {r.needs_verification && (
                    <div style={{ marginTop: 6 }} title={r.verification_reasons.join(", ")}>
                      <Chip tone="a">Stok perlu diverifikasi</Chip>
                      <div className="sub" style={{ fontSize: 12 }}>{r.verification_reasons.join(" · ")}</div>
                    </div>
                  )}
                </td>
                <td style={{ minWidth: 160 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Bar pct={((r.days_left ?? 14) / 14) * 100 + 3} color={COLOR[r.priority]} />
                    <span className="mono">{r.days_left === null ? "-" : r.current_stock > 0 ? `${Math.floor(r.days_left)} hari` : "habis"}</span>
                  </div>
                </td>
                <td className="r mono" style={r.current_stock < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>{r.current_stock}</td>
                <td className="r mono">{r.avg_daily_sales}</td>
                <td className="r mono">{r.suggested_qty ? `${r.suggested_qty} unit` : "-"}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={6}>Tidak ada produk pada prioritas ini.</td></tr>}
          </tbody>
        </table>
      </div>
      <Pager page={page} size={50} total={d.total} onPage={setPage} />
      <div className="sub">{d.note}</div>
    </>
  );
}
