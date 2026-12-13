import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, ErrorBox, Head, Loading, type Tone } from "../components/ui";
import { api } from "../lib/api";
import { rp } from "../lib/format";
import type { Page, StockItem } from "../lib/types";

export function statusChip(p: StockItem): [Tone, string] {
  if (p.status === "minus") return ["r", "Stok minus"];
  if (p.status === "menipis") return ["a", "Menipis"];
  return ["g", "Aman"];
}

export function Stok() {
  const [q, setQ] = useState("");
  const stock = useQuery({ queryKey: ["stock"], queryFn: () => api<Page<StockItem>>("/stock?size=500") });
  const rows = (stock.data?.items ?? []).filter((p) => (p.name + p.sku).toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <Head title="Stok terkini" sub="Stok minus ditandai merah untuk diperiksa lewat stock opname." />
      <input className="in" placeholder="Cari produk" aria-label="Cari produk" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="card" style={{ padding: 0 }}>
        {stock.isLoading ? <div style={{ padding: 24 }}><Loading what="stok" /></div>
          : stock.isError ? <div style={{ padding: 24 }}><ErrorBox error={stock.error} /></div> : (
          <table>
            <thead>
              <tr><th>PRODUK</th><th>KATEGORI</th><th className="r">HARGA</th><th className="r">STOK</th><th className="r">MIN</th><th>STATUS</th></tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const [tone, label] = statusChip(p);
                return (
                  <tr key={p.id}>
                    <td><b>{p.name}</b><div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{p.sku}</div></td>
                    <td>{p.category}</td>
                    <td className="r mono">{rp(p.price)}</td>
                    <td className="r mono" style={p.current_stock < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>{p.current_stock}</td>
                    <td className="r mono">{p.min_stock}</td>
                    <td><Chip tone={tone}>{label}</Chip></td>
                  </tr>
                );
              })}
              {!rows.length && <tr><td colSpan={6}>Produk tidak ditemukan.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
