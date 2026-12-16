import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, ErrorBox, Head, Loading, Pager, useDebounced, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { TYPE_LABEL, wib } from "../lib/format";
import type { Movement, Page, StockItem } from "../lib/types";

const SIZE = 50;
const diffChip = (d: number) =>
  d === 0 ? <Chip tone="g">Sesuai</Chip> : d < 0 ? <Chip tone="a">Minus {Math.abs(d)}</Chip> : <Chip tone="a">Surplus {d}</Chip>;

export function Opname() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [page, setPage] = useState(1);
  const dq = useDebounced(q);
  const stock = useQuery({
    queryKey: ["stock", "opname", dq, onlyDiff, page],
    queryFn: () => api<Page<StockItem>>(`/stock${qs({ q: dq, unresolved: onlyDiff ? "true" : null, page, size: SIZE })}`),
    placeholderData: keepPreviousData,
  });
  // Hitungan fisik disimpan per produk, tetap ada saat pindah halaman atau mencari produk lain.
  const [counts, setCounts] = useState<Record<number, string>>({});
  const [adjust, setAdjust] = useState<StockItem | null>(null);
  const filled = Object.entries(counts).filter(([, v]) => v !== "");

  const save = useMutation({
    mutationFn: (items: { product_id: number; physical_qty: number }[]) =>
      api<{ items: { difference: number }[] }>("/opnames", { body: { items } }),
    onSuccess: (r) => {
      const diff = r.items.filter((i) => i.difference !== 0).length;
      toast(`${r.items.length} produk disimpan${diff ? `, ${diff} berselisih. Pilih "Hanya yang berselisih" untuk menyesuaikan.` : ", semua sesuai."}`);
      setCounts({});
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
  });

  const submit = () => {
    const items = filled.map(([id, v]) => ({ product_id: Number(id), physical_qty: Number(v) }));
    if (!items.length) return toast("Belum ada stok fisik yang diisi.", "err");
    if (items.some((i) => !Number.isInteger(i.physical_qty) || i.physical_qty < 0))
      return toast("Stok fisik harus bilangan bulat 0 atau lebih.", "err");
    save.mutate(items);
  };

  return (
    <>
      <Head
        title="Stock opname"
        sub="Cari produk yang dihitung, masukkan hasil hitung fisik. Selisih tampil otomatis."
        actions={
          <button className="btn p" disabled={save.isPending} onClick={submit}>
            {save.isPending ? "Menyimpan..." : `Simpan hasil opname${filled.length ? ` (${filled.length})` : ""}`}
          </button>
        }
      />
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <input className="in" style={{ flex: 1, minWidth: 220 }} placeholder="Cari nama produk atau kode" aria-label="Cari produk"
          value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <label style={{ display: "flex", gap: 8, alignItems: "center", margin: 0, cursor: "pointer" }}>
          <input type="checkbox" checked={onlyDiff} onChange={(e) => { setOnlyDiff(e.target.checked); setPage(1); }} />
          Hanya yang berselisih
        </label>
      </div>
      <div className="card" style={{ padding: 0 }}>
        {stock.isLoading ? <div style={{ padding: 24 }}><Loading what="stok" /></div>
          : stock.isError ? <div style={{ padding: 24 }}><ErrorBox error={stock.error} /></div> : (
          <table>
            <thead><tr><th>PRODUK</th><th className="r">STOK SISTEM</th><th className="r">STOK FISIK</th><th>SELISIH</th><th /></tr></thead>
            <tbody>
              {stock.data!.items.map((p) => {
                const v = counts[p.id] ?? "";
                return (
                  <tr key={p.id}>
                    <td><b>{p.name}</b><div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{p.sku}</div></td>
                    <td className="r mono" style={p.current_stock < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>{p.current_stock}</td>
                    <td className="r">
                      <input className="in mono r" style={{ width: 90 }} type="number" min={0}
                        aria-label={`Stok fisik ${p.name}`} value={v}
                        onChange={(e) => setCounts({ ...counts, [p.id]: e.target.value })} />
                    </td>
                    <td>
                      {v !== "" ? diffChip(Number(v) - p.current_stock)
                        : p.unresolved_diff !== null ? diffChip(p.unresolved_diff)
                        : p.last_opname_at ? <Chip tone="n">Opname {wib(p.last_opname_at).split(" ").slice(0, 2).join(" ")}</Chip>
                        : <Chip tone="n">Belum pernah di-opname</Chip>}
                    </td>
                    <td>
                      {p.unresolved_diff !== null && (
                        <button className="btn" style={{ minHeight: 36 }} onClick={() => setAdjust(p)}>Sesuaikan</button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {!stock.data!.items.length && (
                <tr><td colSpan={5}>{onlyDiff ? "Tidak ada selisih yang perlu disesuaikan." : "Produk tidak ditemukan."}</td></tr>
              )}
            </tbody>
          </table>
        )}
      </div>
      {stock.data && <Pager page={page} size={SIZE} total={stock.data.total} onPage={setPage} />}
      <div className="sub">Produk yang berselisih disesuaikan setelah hasil opname disimpan. Stok sistem belum berubah sampai disesuaikan.</div>
      {adjust && <AdjustModal p={adjust} onClose={() => setAdjust(null)} />}
    </>
  );
}

function AdjustModal({ p, onClose }: { p: StockItem; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [reason, setReason] = useState("");
  const diff = p.unresolved_diff ?? 0;
  const hist = useQuery({
    queryKey: ["movements", p.id, "last4"],
    queryFn: () => api<Page<Movement>>(`/movements?product_id=${p.id}&size=4`),
  });

  const save = useMutation({
    mutationFn: () => api<{ stock_after: number }>("/adjustments", { body: { product_id: p.id, reason } }),
    onSuccess: (r) => {
      toast(`Stok ${p.name} disesuaikan menjadi ${r.stock_after} dan tercatat di riwayat.`);
      qc.invalidateQueries();
      onClose();
    },
    onError: (e) => toast(e.message, "err"),
  });

  return (
    <div className="ov" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="md" role="dialog" aria-modal="true" aria-label="Penyesuaian stok">
        <h2 style={{ fontSize: 20 }}>Penyesuaian: {p.name}</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 10, textAlign: "center" }}>
          <div className="card" style={{ padding: 12 }}>Sistem<br /><b className="mono" style={{ fontSize: 22 }}>{p.current_stock}</b></div>
          <div className="card" style={{ padding: 12 }}>Fisik<br /><b className="mono" style={{ fontSize: 22 }}>{p.current_stock + diff}</b></div>
          <div className="card" style={{ padding: 12 }}>Selisih<br /><b className="mono" style={{ fontSize: 22, color: "var(--rf)" }}>{diff > 0 ? "+" : ""}{diff}</b></div>
        </div>
        <div>
          <b>Riwayat terakhir</b>
          {hist.isLoading ? <div className="sub">Memuat...</div> : (hist.data?.items ?? []).map((m) => (
            <div key={m.id} className="sub" style={{ fontSize: 13 }}>
              {wib(m.created_at)} · {TYPE_LABEL[m.type]} {m.quantity_change > 0 ? "+" : ""}{m.quantity_change} · {m.user}
            </div>
          ))}
          {hist.data && !hist.data.items.length && <div className="sub">Belum ada riwayat.</div>}
        </div>
        <div>
          <label htmlFor="rs">Alasan penyesuaian (wajib)</label>
          <textarea className="in" id="rs" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="Contoh: barang rusak, salah input penerimaan, hilang" />
        </div>
        <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
          <button className="btn" onClick={onClose} disabled={save.isPending}>Batal</button>
          <button className="btn p" disabled={save.isPending}
            onClick={() => (reason.trim() ? save.mutate() : toast("Alasan wajib diisi.", "err"))}>
            {save.isPending ? "Menyimpan..." : "Simpan penyesuaian"}
          </button>
        </div>
      </div>
    </div>
  );
}
