import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, ErrorBox, Head, Loading, Pager, useDebounced, type Tone } from "../components/ui";
import { api, qs } from "../lib/api";
import { rp } from "../lib/format";
import type { Page, StockItem, StockStatus } from "../lib/types";

export function statusChip(p: StockItem): [Tone, string] {
  if (p.status === "minus") return ["r", "Stok minus"];
  if (p.status === "menipis") return ["a", "Menipis"];
  return ["g", "Aman"];
}

const SIZE = 50;
const STATUS: ["" | StockStatus, string][] = [["", "Semua"], ["minus", "Stok minus"], ["menipis", "Menipis"], ["aman", "Aman"]];

export function Stok() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<"" | StockStatus>("");
  const [page, setPage] = useState(1);
  const dq = useDebounced(q);
  const stock = useQuery({
    queryKey: ["stock", "list", dq, status, page],
    queryFn: () => api<Page<StockItem>>(`/stock${qs({ q: dq, status, page, size: SIZE })}`),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <Head title="Stok terkini" sub="Stok minus ditandai merah untuk diperiksa lewat stock opname." />
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
        <input className="in" style={{ flex: 1, minWidth: 220 }} placeholder="Cari nama produk atau kode" aria-label="Cari produk"
          value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <select className="in" style={{ width: "auto" }} aria-label="Filter status" value={status}
          onChange={(e) => { setStatus(e.target.value as "" | StockStatus); setPage(1); }}>
          {STATUS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>
      <div className="card" style={{ padding: 0 }}>
        {stock.isLoading ? <div style={{ padding: 24 }}><Loading what="stok" /></div>
          : stock.isError ? <div style={{ padding: 24 }}><ErrorBox error={stock.error} /></div> : (
          <table>
            <thead>
              <tr><th>PRODUK</th><th>KATEGORI</th><th className="r">HARGA</th><th className="r">STOK</th><th className="r">MIN</th><th>STATUS</th></tr>
            </thead>
            <tbody>
              {stock.data!.items.map((p) => {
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
              {!stock.data!.items.length && <tr><td colSpan={6}>Produk tidak ditemukan.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {stock.data && <Pager page={page} size={SIZE} total={stock.data.total} onPage={setPage} />}
    </>
  );
}
