import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { Bubble, Chip, ErrorBox, Head, Loading, useToast } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { newKey, rp } from "../lib/format";
import type { Page, SaleOut, StockItem } from "../lib/types";
import { statusChip } from "./Stok";

type Cart = Record<number, number>;

export function Kasir() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("Semua");
  const [cart, setCart] = useState<Cart>({});
  // Satu Idempotency-Key per isi keranjang: kirim ulang (mis. koneksi putus) memakai key yang sama
  // sehingga stok tidak berkurang dua kali; key baru setelah keranjang berubah atau transaksi selesai.
  const key = useRef(newKey());

  const stock = useQuery({
    queryKey: ["stock"],
    queryFn: () => api<Page<StockItem>>("/stock?size=500"),
  });
  const products = stock.data?.items ?? [];
  const byId = useMemo(() => new Map(products.map((p) => [p.id, p])), [products]);
  const cats = useMemo(() => ["Semua", ...new Set(products.map((p) => p.category))], [products]);
  const shown = products.filter(
    (p) => (cat === "Semua" || p.category === cat) && (p.name + p.sku).toLowerCase().includes(q.toLowerCase()),
  );

  const change = (id: number, d: number) => {
    key.current = newKey();
    setCart((c) => {
      const n = { ...c, [id]: (c[id] ?? 0) + d };
      if (n[id] <= 0) delete n[id];
      return n;
    });
  };
  const ids = Object.keys(cart).map(Number);
  const total = ids.reduce((a, i) => a + cart[i] * Number(byId.get(i)?.price ?? 0), 0);

  const pay = useMutation({
    mutationFn: () =>
      api<SaleOut>("/sales", {
        body: { items: ids.map((id) => ({ product_id: id, qty: cart[id] })) },
        headers: { "Idempotency-Key": key.current },
      }),
    onSuccess: (sale) => {
      setCart({});
      key.current = newKey();
      toast(
        sale.warnings.length
          ? `Pembayaran berhasil (${rp(sale.total)}). ${sale.warnings.join(" ")}`
          : `Pembayaran berhasil (${rp(sale.total)}). Stok diperbarui.`,
        sale.warnings.length ? "err" : "ok",
      );
    },
    onError: (e) => {
      const msg = e instanceof ApiError ? e.message : "Transaksi gagal.";
      toast(`${msg} Stok tidak berubah.`, "err");
      // Gagal karena aturan bisnis: keranjang perlu diubah, jadi siapkan key baru.
      if (e instanceof ApiError && e.status !== 0) key.current = newKey();
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["stock"] }),
  });

  return (
    <>
      <Head title="Kasir" sub="Pilih produk, lalu bayar. Stok berkurang setelah transaksi berhasil." />
      <div className="pos" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) 340px", gap: 24, alignItems: "start" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <input className="in" placeholder="Cari nama produk atau kode" aria-label="Cari produk"
            style={{ borderRadius: 999 }} value={q} onChange={(e) => setQ(e.target.value)} />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {cats.map((c) => (
              <button key={c} className={`chip ${c === cat ? "cg" : "cn"}`} onClick={() => setCat(c)}>
                {c}
              </button>
            ))}
          </div>
          {stock.isLoading ? <Loading what="produk" /> : stock.isError ? <ErrorBox error={stock.error} /> : (
            <div className="pg">
              {shown.map((p) => {
                const [tone] = statusChip(p);
                return (
                  <div className="pc" key={p.id}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <Bubble name="pkg" bg="#DCFCE7" fg="#166534" />
                      <Chip tone={tone}>{p.current_stock < 0 ? `Minus ${p.current_stock}` : `${p.current_stock} pcs`}</Chip>
                    </div>
                    <div>
                      <div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{p.sku}</div>
                      <b>{p.name}</b>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <span className="mono" style={{ fontWeight: 600, color: "var(--gt)" }}>{rp(p.price)}</span>
                      <button className="add" aria-label={`Tambah ${p.name}`} disabled={pay.isPending}
                        onClick={() => change(p.id, 1)}>+</button>
                    </div>
                  </div>
                );
              })}
              {!shown.length && <div className="sub">Produk tidak ditemukan.</div>}
            </div>
          )}
        </div>

        <div className="card">
          <h2 style={{ fontSize: 18, marginBottom: 12 }}>Keranjang</h2>
          {ids.length ? ids.map((id) => {
            const p = byId.get(id);
            if (!p) return null;
            return (
              <div key={id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderTop: "1px solid var(--bd)" }}>
                <div style={{ flex: 1 }}>
                  <b>{p.name}</b>
                  <div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{rp(p.price)}</div>
                </div>
                <button className="btn" style={{ minHeight: 36, padding: "0 12px" }} aria-label={`Kurangi ${p.name}`}
                  disabled={pay.isPending} onClick={() => change(id, -1)}>-</button>
                <b className="mono">{cart[id]}</b>
                <button className="btn" style={{ minHeight: 36, padding: "0 12px" }} aria-label={`Tambah satu ${p.name}`}
                  disabled={pay.isPending} onClick={() => change(id, 1)}>+</button>
              </div>
            );
          }) : <div className="sub" style={{ padding: "12px 0" }}>Keranjang masih kosong.</div>}
          <div style={{ background: "var(--gb)", color: "var(--gf)", borderRadius: 12, padding: 16, display: "flex", justifyContent: "space-between", alignItems: "baseline", margin: "14px 0" }}>
            <span>Total</span>
            <b className="mono" style={{ fontSize: 24 }}>{rp(total)}</b>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <button className="btn p" disabled={pay.isPending || !ids.length} onClick={() => pay.mutate()}>
              {pay.isPending ? "Memproses..." : "Proses pembayaran"}
            </button>
            <button className="btn" disabled={pay.isPending || !ids.length}
              onClick={() => { setCart({}); key.current = newKey(); }}>Batalkan</button>
          </div>
          <div className="sub" style={{ fontSize: 13, marginTop: 12 }}>
            Transaksi gagal atau ganda tidak mengubah stok. Penjualan yang membuat stok minus tetap diproses dan
            ditandai merah.
          </div>
        </div>
      </div>
    </>
  );
}
