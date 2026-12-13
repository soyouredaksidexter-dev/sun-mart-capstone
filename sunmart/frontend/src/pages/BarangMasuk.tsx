import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ErrorBox, Head, Loading, useToast } from "../components/ui";
import { api } from "../lib/api";
import type { Page, StockItem } from "../lib/types";

export function BarangMasuk() {
  const qc = useQueryClient();
  const toast = useToast();
  const stock = useQuery({ queryKey: ["stock"], queryFn: () => api<Page<StockItem>>("/stock?size=500") });
  const [pid, setPid] = useState("");
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");

  const save = useMutation({
    mutationFn: () =>
      api<{ items: { name: string; qty: number; stock_after: number }[] }>("/goods-receipts", {
        body: { items: [{ product_id: Number(pid || stock.data?.items[0]?.id), qty: Number(qty), supplier_note: note || null }] },
      }),
    onSuccess: (r) => {
      const it = r.items[0];
      toast(`Barang masuk dicatat. ${it.name} bertambah ${it.qty}, stok sekarang ${it.stock_after}.`);
      setQty("");
      setNote("");
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
  });

  if (stock.isLoading) return <Loading what="produk" />;
  if (stock.isError) return <ErrorBox error={stock.error} />;

  return (
    <>
      <Head title="Barang masuk" sub="Stok bertambah otomatis dan tercatat di riwayat." />
      <div className="card" style={{ maxWidth: 560 }}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (!(Number(qty) > 0)) return toast("Jumlah harus lebih dari 0.", "err");
            save.mutate();
          }}
          style={{ display: "flex", flexDirection: "column", gap: 14 }}
        >
          <div>
            <label htmlFor="m1">Produk</label>
            <select className="in" id="m1" value={pid} onChange={(e) => setPid(e.target.value)}>
              {stock.data!.items.map((p) => (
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
