import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Bar, Chip, ErrorBox, Icon, Loading, Tile } from "../components/ui";
import { DownloadButton } from "./Riwayat";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ROLE_LABEL } from "../lib/format";
import type { CheckItem, Dashboard as D } from "../lib/types";
import { prioTone } from "./Restock";
import { SalesAnalytics } from "./Analisis";

function checkChip(i: CheckItem) {
  if (i.current_stock < 0) return <Chip tone="r">Stok minus</Chip>;
  if (i.unresolved_diff !== null)
    return <Chip tone="a">Selisih {i.unresolved_diff > 0 ? "+" : ""}{i.unresolved_diff}</Chip>;
  return <Chip tone="n">Belum di-opname</Chip>;
}

export function Dashboard() {
  const { user } = useAuth();
  const [tab, setTab] = useState<"stok" | "analisis">("stok");
  const owner = user?.role === "pemilik";
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<D>("/dashboard") });
  if (q.isLoading) return <Loading what="dashboard" />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data;

  return (
    <>
      <div className="hero">
        <div>
          <h2 style={{ fontSize: 24 }}>Selamat datang, {user ? ROLE_LABEL[user.role] : ""}</h2>
          <p style={{ margin: "6px 0 0", color: "#DCFCE7" }}>
            {d.needs_check} produk perlu diperiksa dan {d.needs_restock} perlu restock.
          </p>
        </div>
        <DownloadButton variant="w" />
      </div>
      {/* Pemilik: dua tab supaya ringkasan stok dan analisis penjualan tidak ditumpuk. */}
      {owner && (
        <div className="tabs" role="tablist" aria-label="Isi dashboard">
          <button role="tab" aria-selected={tab === "stok"} className={tab === "stok" ? "on" : ""} onClick={() => setTab("stok")}>
            <Icon name="dash" size={18} /> Ringkasan stok
          </button>
          <button role="tab" aria-selected={tab === "analisis"} className={tab === "analisis" ? "on" : ""} onClick={() => setTab("analisis")}>
            <Icon name="chart" size={18} /> Analisis penjualan
          </button>
        </div>
      )}
      {owner && tab === "analisis" ? <SalesAnalytics /> : (<>
      <div className="g3">
        <Tile icon="warn" bg="#FEF3C7" fg="#92400E" label="Perlu diperiksa" value={d.needs_check} />
        <Tile icon="trend" bg="#FEE2E2" fg="#991B1B" label="Perlu restock" value={d.needs_restock} />
        <Tile icon="ok" bg="#DCFCE7" fg="#166534" label="Stok aman" value={d.stock_safe} />
      </div>
      <div className="g2">
        <div className="card">
          <h2 style={{ fontSize: 18, marginBottom: 4 }}>Produk selisih atau stok minus</h2>
          <div className="sub" style={{ marginBottom: 12 }}>
            {d.check_items.length < d.needs_check ? `${d.check_items.length} teratas dari ${d.needs_check.toLocaleString("id-ID")}; minus dan selisih didahulukan.` : "Perlu dicocokkan dengan stok fisik."}
          </div>
          <table>
            <thead><tr><th>PRODUK</th><th className="r">STOK</th><th>STATUS</th></tr></thead>
            <tbody>
              {d.check_items.map((i) => (
                <tr key={i.product_id}>
                  <td><b>{i.name}</b></td>
                  <td className="r mono" style={i.current_stock < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>{i.current_stock}</td>
                  <td>{checkChip(i)}</td>
                </tr>
              ))}
              {!d.check_items.length && <tr><td colSpan={3}>Semua produk sudah terverifikasi.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h2 style={{ fontSize: 18, marginBottom: 4 }}>Perlu restock</h2>
          <div className="sub" style={{ marginBottom: 12 }}>
            {d.ai_origin_date
              ? `Dari model AI (forecast ${new Date(`${d.ai_origin_date}T00:00:00+07:00`).toLocaleDateString("id-ID", { day: "numeric", month: "long" })}). `
              : "Belum ada data dari model AI. Buka Rekomendasi restock lalu klik Perbarui dari AI. "}
            {d.restock_items.length < d.needs_restock ? `${d.restock_items.length} paling mendesak dari ${d.needs_restock.toLocaleString("id-ID")}.` : d.restock_items.length ? "Paling mendesak di atas." : ""}
          </div>
          {d.restock_items.map((r) => (
            <div key={r.product_id} style={{ padding: "12px 0", borderTop: "1px solid var(--bd)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8, gap: 8 }}>
                <b>{r.name}</b>
                <Chip tone={prioTone(r.priority)}>{r.priority}</Chip>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <Bar pct={((r.days_left ?? 14) / 14) * 100 + 4} color={r.priority === "Kritis" ? "#EF4444" : "#F59E0B"} />
                <span className="mono" style={{ fontSize: 12, color: "var(--mu)", minWidth: 56, textAlign: "right" }}>
                  {r.current_stock > 0 && r.days_left !== null ? `${Math.floor(r.days_left)} hari` : "habis"}
                </span>
              </div>
            </div>
          ))}
          {!d.restock_items.length && (
            <div className="sub" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <Icon name="ok" /> {d.ai_origin_date ? "Tidak ada produk yang perlu restock." : "Menunggu data dari model AI."}
            </div>
          )}
        </div>
      </div>
      </>)}
    </>
  );
}
