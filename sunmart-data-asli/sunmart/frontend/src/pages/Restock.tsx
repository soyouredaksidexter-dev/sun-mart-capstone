import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Bar, Chip, ErrorBox, Head, Icon, Loading, Pager, Tile, useDebounced, useToast, type Tone } from "../components/ui";
import { ApiError, api, qs } from "../lib/api";
import { wib } from "../lib/format";
import type { AIPage, AIStatus, AISync, Priority } from "../lib/types";

export const prioTone = (p: Priority | AIStatus): Tone =>
  p === "Kritis" ? "r" : p === "Segera restock" ? "a" : p === "Aman" ? "g" : "n";
const COLOR: Record<string, string> = { Kritis: "#EF4444", "Segera restock": "#F59E0B", Aman: "#22C55E" };
const FILTERS: ("Semua" | AIStatus)[] = ["Semua", "Kritis", "Segera restock", "Cek manual", "Aman", "Belum dihitung"];
const FORECAST_STATUS: Record<string, string> = {
  ok: "riwayat cukup", tidak_menentu: "penjualan tidak menentu", riwayat_kurang: "riwayat penjualan kurang",
  tidak_laku_30_hari: "tidak laku 30 hari",
};
const PAGE_SIZE = 50;
const SYNC_STEP = 500;
const num = (v: number | null, d = 1) => (v === null ? "-" : v.toLocaleString("id-ID", { maximumFractionDigits: d }));
const day = (iso: string | null) =>
  iso ? new Date(`${iso}T00:00:00+07:00`).toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "-";

/** Rekomendasi restock HANYA dari model AI tim AE: forecast mingguan (Senin 06.00) + hitungan restock dengan stok kita. */
export function Restock() {
  const qc = useQueryClient();
  const toast = useToast();
  const [filt, setFilt] = useState<"Semua" | AIStatus>("Semua");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [page, setPage] = useState(1);
  const [sync, setSync] = useState<{ done: number; total: number } | null>(null);
  const stop = useRef(false);
  const tried = useRef(new Set<number>());

  const list = useQuery({
    queryKey: ["restock-ai", filt, dq, page],
    queryFn: () => api<AIPage>(`/restock/ai${qs({ status: filt === "Semua" ? null : filt, q: dq, page, size: PAGE_SIZE })}`),
    placeholderData: keepPreviousData,
  });

  // Stok berubah sejak dihitung (ada penjualan/barang masuk) -> hitung ulang produk di halaman ini saja.
  useEffect(() => {
    const ids = (list.data?.items ?? []).filter((i) => i.stock_changed && !tried.current.has(i.product_id)).map((i) => i.product_id);
    if (!ids.length || sync) return;
    ids.forEach((i) => tried.current.add(i));
    api<{ updated: number }>("/restock/ai/refresh", { body: { product_ids: ids } })
      .then((r) => { if (r.updated) qc.invalidateQueries({ queryKey: ["restock-ai"] }); })
      .catch(() => { /* tetap tampilkan hasil lama dengan tanda "stok berubah" */ });
  }, [list.data, sync, qc]);

  const runSync = async () => {
    stop.current = false;
    setSync({ done: 0, total: 0 });
    try {
      let offset: number | null | undefined = 0;
      let step = SYNC_STEP;
      while (offset !== null && offset !== undefined && !stop.current) {
        let r: AISync;
        try {
          r = await api<AISync>("/restock/ai/sync", { body: { offset, limit: step } });
        } catch (e) {
          // Server AE lambat (504) -> perkecil tahap lalu ulangi offset yang sama.
          if (e instanceof ApiError && e.status === 504 && step > 50) { step = Math.floor(step / 2); continue; }
          throw e;
        }
        setSync({ done: r.done, total: r.total });
        offset = r.next_offset === null || r.next_offset === undefined ? null : offset + step;
      }
      tried.current.clear();
      toast(stop.current ? "Pembaruan dihentikan; sebagian produk sudah diperbarui." : "Rekomendasi restock sudah diperbarui dari model AI.");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Gagal menghubungi layanan AI.", "err");
    } finally {
      setSync(null);
      qc.invalidateQueries();
    }
  };

  if (list.isLoading) return <Loading what="rekomendasi" />;
  if (list.isError || !list.data) return <ErrorBox error={list.error} />;
  const d = list.data;
  const s = d.sync;
  const never = !s.origin_date;

  return (
    <>
      <Head title="Rekomendasi restock"
        sub="Dari model AI tim AE: perkiraan penjualan 7 hari ke depan (dihitung tiap Senin pukul 06.00) dibandingkan dengan stok terkini, lalu diberi prioritas dan usulan jumlah beli." />

      <div className="card">
        <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap", justifyContent: "space-between" }}>
          <div style={{ flex: "1 1 360px" }}>
            <h2 style={{ fontSize: 18, marginBottom: 6 }}>{never ? "Belum ada data dari AI" : `Forecast ${day(s.origin_date)}`}</h2>
            <div className="sub" style={{ margin: 0 }}>
              {never
                ? "Klik Perbarui dari AI untuk mengambil hasil forecast terbaru dari tim AE (sekitar 1 menit untuk 10.000 produk)."
                : <>
                  {s.total.toLocaleString("id-ID")} produk di-forecast{s.model_version ? ` · model ${s.model_version}` : ""}
                  {s.finished_at ? ` · diperbarui ${wib(s.finished_at)}` : ` · pembaruan terakhir belum selesai (${s.done}/${s.total})`}
                  {s.warning ? ` · ${s.warning}` : ""}
                </>}
            </div>
            {s.is_forecast_outdated && <div style={{ marginTop: 8 }}><Chip tone="a">Forecast sudah lebih dari seminggu, minta tim AE menjalankan ulang</Chip></div>}
          </div>
          {sync ? <button className="btn" onClick={() => { stop.current = true; }}>Hentikan</button>
            : <button className="btn p" onClick={runSync}><Icon name="sync" size={18} />Perbarui dari AI</button>}
        </div>
        {sync && (
          <div style={{ marginTop: 14 }}>
            <div className="sub" style={{ marginBottom: 6 }}>
              Mengambil forecast dan menghitung restock… {sync.done.toLocaleString("id-ID")}{sync.total ? ` dari ${sync.total.toLocaleString("id-ID")}` : ""} produk
            </div>
            <Bar pct={sync.total ? (sync.done / sync.total) * 100 + 2 : 2} color="#15803D" />
          </div>
        )}
      </div>

      <div className="g3" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))" }}>
        <Tile icon="warn" bg="#FEE2E2" fg="#991B1B" label="Kritis" value={d.counts.Kritis} />
        <Tile icon="trend" bg="#FEF3C7" fg="#92400E" label="Segera restock" value={d.counts["Segera restock"]} />
        <Tile icon="clip" bg="#E5E7EB" fg="#374151" label="Cek manual" value={d.counts["Cek manual"]} />
        <Tile icon="ok" bg="#DCFCE7" fg="#166534" label="Aman" value={d.counts.Aman} />
      </div>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {FILTERS.map((x) => (
            <button key={x} className={`chip ${x === filt ? "cg" : "cn"}`} onClick={() => { setFilt(x); setPage(1); }}>
              {x}{x !== "Semua" && ` (${d.counts[x].toLocaleString("id-ID")})`}
            </button>
          ))}
        </div>
        <input className="in" style={{ flex: "1 1 220px" }} placeholder="Cari produk, kode, atau barcode" aria-label="Cari produk"
          value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      </div>

      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead><tr>
            <th>STATUS</th><th>PRODUK</th><th>PERKIRAAN HABIS</th><th className="r">STOK</th>
            <th className="r">PREDIKSI 7 HARI</th><th className="r">USULAN BELI</th>
          </tr></thead>
          <tbody>
            {d.items.map((r) => (
              <tr key={r.product_id}>
                <td style={{ whiteSpace: "nowrap" }}>
                  <Chip tone={prioTone(r.status)}>{r.status}</Chip>
                  {r.tier && <div className="sub" style={{ fontSize: 12, marginTop: 4 }}>Tier {r.tier}</div>}
                </td>
                <td style={{ minWidth: 240 }}>
                  <b>{r.name}</b>
                  {r.summary && <div className="sub" style={{ fontSize: 12, marginTop: 2 }}>{r.summary}</div>}
                  {r.forecast_status && r.forecast_status !== "ok" && (
                    <div className="sub" style={{ fontSize: 12 }}>Catatan AI: {FORECAST_STATUS[r.forecast_status] ?? r.forecast_status}</div>
                  )}
                  {r.needs_verification && (
                    <div style={{ marginTop: 6 }} title={r.verification_reasons.join(", ")}>
                      <Chip tone="a">Stok perlu diverifikasi</Chip>
                      <div className="sub" style={{ fontSize: 12 }}>{r.verification_reasons.join(" · ")}</div>
                    </div>
                  )}
                </td>
                <td style={{ minWidth: 160 }}>
                  {r.status === "Belum dihitung" ? <span className="sub">-</span> : (
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <Bar pct={((r.days_left ?? 14) / 14) * 100 + 3} color={COLOR[r.status] ?? "#9CA3AF"} />
                      <span className="mono">{r.days_left === null ? "-" : r.current_stock > 0 ? `${Math.floor(r.days_left)} hari` : "habis"}</span>
                    </div>
                  )}
                </td>
                <td className="r mono" style={r.current_stock < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>
                  {r.current_stock}
                  {r.stock_changed && <div className="sub" style={{ fontSize: 11, fontFamily: "inherit" }}>dihitung saat {r.stock_used}</div>}
                </td>
                <td className="r mono">{num(r.forecast_7d)}</td>
                <td className="r mono" style={{ fontWeight: 600 }}>{r.suggested_order ? `${r.suggested_order} unit` : "-"}</td>
              </tr>
            ))}
            {!d.items.length && <tr><td colSpan={6}>{never ? "Belum ada data. Klik Perbarui dari AI." : "Tidak ada produk pada filter ini."}</td></tr>}
          </tbody>
        </table>
      </div>
      <Pager page={page} size={PAGE_SIZE} total={d.total} onPage={setPage} />
      <div className="sub">
        Usulan beli dalam satuan terkecil dan bukan pesanan otomatis; tetap periksa stok fisik produk yang ditandai perlu diverifikasi.
        {d.counts["Belum dihitung"] > 0 && ` ${d.counts["Belum dihitung"].toLocaleString("id-ID")} produk belum ada di forecast AI (mis. produk baru) dan akan ikut pada forecast Senin berikutnya.`}
      </div>
    </>
  );
}
