import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Head, useDebounced, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import type { Page, StockItem } from "../lib/types";

export function BarangMasuk() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const found = useQuery({
    queryKey: ["stock", "pick", dq],
    queryFn: () => api<Page<StockItem>>(`/stock${qs({ q: dq, size: 30 })}`),
    placeholderData: keepPreviousData,
  });
  const [pick, setPick] = useState<StockItem | null>(null);
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");

  const save = useMutation({
    mutationFn: () =>
      api<{ items: { name: string; qty: number; stock_after: number }[] }>("/goods-receipts", {
        body: { items: [{ product_id: pick!.id, qty: Number(qty), supplier_note: note || null }] },
      }),
    onSuccess: (r) => {
      const it = r.items[0];
      toast(`Barang masuk dicatat. ${it.name} bertambah ${it.qty}, stok sekarang ${it.stock_after}.`);
      setQty("");
      setNote("");
      setPick((p) => (p ? { ...p, current_stock: it.stock_after } : p));
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
  });

  const options = found.data?.items ?? [];

  return (
    <>
      <Head title="Barang masuk" sub="Stok bertambah otomatis dan tercatat di riwayat." />
      <div className="card" style={{ maxWidth: 560 }}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (!pick) return toast("Pilih produk terlebih dahulu.", "err");
            if (!(Number(qty) > 0)) return toast("Jumlah harus lebih dari 0.", "err");
            save.mutate();
          }}
          style={{ display: "flex", flexDirection: "column", gap: 14 }}
        >
          <div>
            <label htmlFor="m0">Cari produk</label>
            <input className="in" id="m0" placeholder="Ketik nama atau kode/barcode" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div>
            <label htmlFor="m1">Produk</label>
            <select className="in" id="m1" value={pick?.id ?? ""}
              onChange={(e) => setPick(options.find((p) => p.id === Number(e.target.value)) ?? null)}>
              <option value="" disabled>
                {options.length ? `Pilih dari ${options.length} hasil${found.data && found.data.total > options.length ? " teratas" : ""}` : "Tidak ada hasil"}
              </option>
              {pick && !options.some((p) => p.id === pick.id) && <option value={pick.id}>{pick.name} (stok {pick.current_stock})</option>}
              {options.map((p) => (
                <option key={p.id} value={p.id}>{p.name} (stok {p.current_stock})</option>
              ))}
            </select>
          </div>
          <div><label htmlFor="m2">Jumlah masuk</label>
            <input className="in" id="m2" type="number" min={1} required value={qty} onChange={(e) => setQty(e.target.value)} /></div>
          <div><label htmlFor="m3">Pemasok atau catatan</label>
            <input className="in" id="m3" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          <button className="btn p" type="submit" disabled={save.isPending}>
            {save.isPending ? "Menyimpan..." : "Catat barang masuk"}
          </button>
        </form>
      </div>
    </>
  );
}
