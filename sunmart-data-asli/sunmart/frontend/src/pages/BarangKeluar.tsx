import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Head, Icon, useDebounced, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import type { Page, StockItem } from "../lib/types";

type Line = { p: StockItem; qty: number };

/** Barang keluar selain penjualan kasir: grosir, rusak, retur ke supplier, pemakaian sendiri. */
export function BarangKeluar() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const found = useQuery({
    queryKey: ["stock", "pick-out", dq],
    queryFn: () => api<Page<StockItem>>(`/stock${qs({ q: dq, size: 30 })}`),
    placeholderData: keepPreviousData,
  });
  const reasons = useQuery({ queryKey: ["issue-reasons"], queryFn: () => api<string[]>("/goods-issues/reasons") });
  const [pick, setPick] = useState<StockItem | null>(null);
  const [qty, setQty] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [reason, setReason] = useState("Penjualan grosir");
  const [note, setNote] = useState("");
  const options = found.data?.items ?? [];

  const addLine = () => {
    if (!pick) return toast("Pilih produk terlebih dahulu.", "err");
    const n = Number(qty);
    if (!(n > 0)) return toast("Jumlah harus lebih dari 0.", "err");
    const already = lines.find((l) => l.p.id === pick.id)?.qty ?? 0;
    if (already + n > pick.current_stock)
      return toast(`Stok ${pick.name} di sistem hanya ${pick.current_stock}.`, "err");
    setLines((ls) => (ls.some((l) => l.p.id === pick.id)
      ? ls.map((l) => (l.p.id === pick.id ? { ...l, qty: l.qty + n } : l))
      : [...ls, { p: pick, qty: n }]));
    setQty("");
  };

  const save = useMutation({
    mutationFn: () =>
      api<{ id: number; items: { name: string; qty: number; stock_after: number }[] }>("/goods-issues", {
        body: { reason, note: note || null, items: lines.map((l) => ({ product_id: l.p.id, qty: l.qty })) },
      }),
    onSuccess: (r) => {
      const n = r.items.reduce((a, i) => a + i.qty, 0);
      toast(`Barang keluar #${r.id} dicatat: ${r.items.length} produk, ${n} unit (${reason}).`);
      setLines([]);
      setNote("");
      setPick(null);
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
  });

  return (
    <>
      <Head title="Barang keluar" sub="Untuk barang yang keluar bukan lewat kasir: penjualan grosir, rusak/kedaluwarsa, retur ke supplier, atau pemakaian sendiri. Stok berkurang dan tercatat di riwayat." />
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(320px,1fr))", gap: 20, alignItems: "start" }}>
        <div className="card">
          <h2 style={{ fontSize: 18, marginBottom: 14 }}>1. Pilih barang</h2>
          <form onSubmit={(e: FormEvent) => { e.preventDefault(); addLine(); }} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div><label htmlFor="o0">Cari produk</label>
              <input className="in" id="o0" placeholder="Ketik nama atau scan barcode" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div><label htmlFor="o1">Produk</label>
              <select className="in" id="o1" value={pick?.id ?? ""}
                onChange={(e) => setPick(options.find((p) => p.id === Number(e.target.value)) ?? null)}>
                <option value="" disabled>{options.length ? `Pilih dari ${options.length} hasil` : "Tidak ada hasil"}</option>
                {options.map((p) => <option key={p.id} value={p.id}>{p.name} (stok {p.current_stock})</option>)}
              </select></div>
            <div><label htmlFor="o2">Jumlah keluar</label>
              <input className="in" id="o2" type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} /></div>
            <button className="btn" type="submit"><Icon name="plus" size={18} />Tambah ke daftar</button>
          </form>
        </div>
        <div className="card">
          <h2 style={{ fontSize: 18, marginBottom: 14 }}>2. Daftar barang keluar</h2>
          {lines.length ? (
            <table style={{ marginBottom: 14 }}>
              <thead><tr><th>PRODUK</th><th className="r">JUMLAH</th><th className="r">STOK SESUDAH</th><th /></tr></thead>
              <tbody>
                {lines.map((l) => (
                  <tr key={l.p.id}>
                    <td><b>{l.p.name}</b></td>
                    <td className="r mono">{l.qty}</td>
                    <td className="r mono">{l.p.current_stock - l.qty}</td>
                    <td className="r"><button className="btn" style={{ minHeight: 30, padding: "0 10px", fontSize: 13 }}
                      onClick={() => setLines((ls) => ls.filter((x) => x.p.id !== l.p.id))}>Hapus</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="sub" style={{ marginBottom: 14 }}>Belum ada barang. Pilih barang di kiri lalu klik Tambah ke daftar.</div>}
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div><label htmlFor="o3">Alasan</label>
              <select className="in" id="o3" value={reason} onChange={(e) => setReason(e.target.value)}>
                {(reasons.data ?? ["Penjualan grosir"]).map((r) => <option key={r}>{r}</option>)}
              </select></div>
            <div><label htmlFor="o4">Keterangan {reason === "Lainnya" ? "(wajib)" : "(opsional)"}</label>
              <input className="in" id="o4" maxLength={300} placeholder={reason === "Penjualan grosir" ? "mis. nama toko/pembeli grosir" : ""}
                value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <button className="btn p" disabled={!lines.length || save.isPending || (reason === "Lainnya" && !note.trim())}
              onClick={() => save.mutate()}>
              {save.isPending ? "Menyimpan..." : `Catat barang keluar (${lines.length} produk)`}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
