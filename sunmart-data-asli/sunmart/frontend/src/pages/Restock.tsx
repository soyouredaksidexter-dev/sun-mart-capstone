import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Bar, Chip, ErrorBox, Head, Icon, Loading, Pager, Tile, useToast, type Tone } from "../components/ui";
import { api, qs } from "../lib/api";
import { wib } from "../lib/format";
import type { AIRestockItem, AIRestockOut, AIStatus, Priority, RecommendationPage } from "../lib/types";

export const prioTone = (p: Priority): Tone => (p === "Kritis" ? "r" : p === "Aman" ? "g" : "a");
const COLOR: Record<Priority, string> = { Kritis: "#EF4444", "Segera restock": "#F59E0B", Aman: "#22C55E" };
const FILTERS: ("Semua" | Priority)[] = ["Semua", "Kritis", "Segera restock", "Aman"];
const aiTone = (s: AIStatus): Tone => (s === "Cek manual" ? "n" : prioTone(s));
const BATCH = 20; // model AE: ±6 detik per 20 produk
const dayWIB = (iso: string) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Asia/Jakarta" });
const FORECAST_STATUS: Record<string, string> = {
  ok: "riwayat cukup", tidak_menentu: "penjualan tidak menentu", riwayat_kurang: "riwayat penjualan kurang",
  tidak_laku_30_hari: "tidak laku 30 hari",
};

export function Restock() {
  const [filt, setFilt] = useState<"Semua" | Priority>("Semua");
  const [page, setPage] = useState(1);
  const toast = useToast();
  const [ai, setAi] = useState<Record<number, AIRestockItem>>({});
  const [aiMeta, setAiMeta] = useState<AIRestockOut | null>(null);
  const [origin, setOrigin] = useState("");
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const stop = useRef(false);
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
  const defaultOrigin = a.sales_data_until ? dayWIB(a.sales_data_until) : "";
  const shownAi = rows.filter((r) => ai[r.product_id]).length;

  // Kirim produk di halaman ini ke model AE per 20 produk, berurutan, supaya tiap panggilan singkat.
  const runAI = async () => {
    const ids = rows.map((r) => r.product_id);
    stop.current = false;
    setProgress({ done: 0, total: ids.length });
    try {
      for (let i = 0; i < ids.length && !stop.current; i += BATCH) {
        const out = await api<AIRestockOut>("/restock/ai", {
          body: { product_ids: ids.slice(i, i + BATCH), origin_date: origin || defaultOrigin || null },
        });
        setAi((prev) => ({ ...prev, ...Object.fromEntries(out.items.map((x) => [x.product_id, x])) }));
        setAiMeta(out);
        setProgress({ done: Math.min(i + BATCH, ids.length), total: ids.length });
      }
      toast(stop.current ? "Perhitungan AI dihentikan." : "Rekomendasi AI selesai dihitung.");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Gagal menghubungi layanan AI.", "err");
    } finally {
      setProgress(null);
    }
  };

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
      <div className="card">
        <div style={{ display: "flex", gap: 16, alignItems: "end", flexWrap: "wrap", justifyContent: "space-between" }}>
          <div style={{ flex: "1 1 320px" }}>
            <h2 style={{ fontSize: 18, marginBottom: 6 }}>Rekomendasi AI</h2>
            <div className="sub" style={{ margin: 0 }}>
              Model tim AE memperkirakan penjualan 7 hari ke depan dari data 56 hari, lalu menghitung usulan beli
              untuk {rows.length} produk di halaman ini (±6 detik per 20 produk).
            </div>
          </div>
          <div>
            <label htmlFor="ai-origin">Tanggal acuan</label>
            <input className="in" id="ai-origin" type="date" value={origin || defaultOrigin}
              onChange={(e) => setOrigin(e.target.value)} disabled={!!progress} />
          </div>
          {progress ? (
            <button className="btn" onClick={() => { stop.current = true; }}>Hentikan</button>
          ) : (
            <button className="btn p" disabled={!rows.length} onClick={runAI}>
              <Icon name="trend" size={18} />Hitung dengan AI
            </button>
          )}
        </div>
        {progress && (
          <div style={{ marginTop: 14 }}>
            <div className="sub" style={{ marginBottom: 6 }}>
              Sedang menghitung prediksi… {progress.done} dari {progress.total} produk selesai
            </div>
            <Bar pct={(progress.done / progress.total) * 100 + 2} color="#15803D" />
          </div>
        )}
        {aiMeta && !progress && (
          <div className="sub" style={{ marginTop: 12, fontSize: 13 }}>
            Hasil AI untuk {shownAi} produk di halaman ini · data {aiMeta.start_date} s.d. {aiMeta.origin_date}
            {aiMeta.model_version ? ` · model ${aiMeta.model_version}` : ""}
            {aiMeta.warning ? ` · ${aiMeta.warning}` : ""}
            {aiMeta.is_forecast_outdated && <> · <Chip tone="a">Forecast sudah lama</Chip></>}
          </div>
        )}
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {FILTERS.map((x) => (
          <button key={x} className={`chip ${x === filt ? "cg" : "cn"}`} onClick={() => { setFilt(x); setPage(1); }}>{x}</button>
        ))}
      </div>
      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead><tr><th>PRIORITAS</th><th>PRODUK</th><th>SISA STOK</th><th className="r">STOK</th><th className="r">JUAL/HARI</th><th className="r">USULAN BELI</th>{shownAi > 0 && <><th>AI: STATUS</th><th className="r">AI: PREDIKSI 7 HARI</th><th className="r">AI: USULAN BELI</th></>}</tr></thead>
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
                {shownAi > 0 && <AICells x={ai[r.product_id]} />}
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={shownAi > 0 ? 9 : 6}>Tidak ada produk pada prioritas ini.</td></tr>}
          </tbody>
        </table>
      </div>
      <Pager page={page} size={50} total={d.total} onPage={setPage} />
      <div className="sub">{d.note}</div>
    </>
  );
}

function AICells({ x }: { x?: AIRestockItem }) {
  if (!x) return <><td className="sub">-</td><td /><td /></>;
  const why = [x.summary, x.forecast_status && FORECAST_STATUS[x.forecast_status], ...x.flags].filter(Boolean).join(" · ");
  return (
    <>
      <td style={{ minWidth: 150 }} title={why}>
        <Chip tone={aiTone(x.status)}>{x.status}</Chip>
        <div className="sub" style={{ fontSize: 12, marginTop: 4, maxWidth: 240 }}>
          {x.tier && `Tier ${x.tier}`}{x.days_left !== null && ` · habis ±${Math.floor(x.days_left)} hari`}
        </div>
        {x.summary && <div className="sub" style={{ fontSize: 12, maxWidth: 240 }}>{x.summary}</div>}
      </td>
      <td className="r mono">{x.forecast_7d === null ? "-" : x.forecast_7d.toLocaleString("id-ID", { maximumFractionDigits: 1 })}</td>
      <td className="r mono" style={{ fontWeight: 600 }}>{x.suggested_order ? `${x.suggested_order} unit` : "-"}</td>
    </>
  );
}
