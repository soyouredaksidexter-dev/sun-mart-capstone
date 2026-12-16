import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Bubble, CategoryPicker, Chip, ErrorBox, Head, Icon, Loading, useDebounced, useToast } from "../components/ui";
import { ApiError, api, qs } from "../lib/api";
import { newKey, rp } from "../lib/format";
import type { Page, SaleOut, StockItem } from "../lib/types";
import { statusChip } from "./Stok";

/** Keranjang menyimpan produknya sendiri, jadi tetap utuh walau hasil pencarian berganti. */
type Cart = Record<number, { p: StockItem; qty: number }>;
const SHOW = 60;

export function Kasir() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("Semua");
  const [cart, setCart] = useState<Cart>({});
  // Satu Idempotency-Key per isi keranjang: kirim ulang (mis. koneksi putus) memakai key yang sama
  // sehingga stok tidak berkurang dua kali; key baru setelah keranjang berubah atau transaksi selesai.
  const key = useRef(newKey());
  const dq = useDebounced(q);

  const cats = useQuery({ queryKey: ["categories"], queryFn: () => api<string[]>("/categories") });
  const stock = useQuery({
    queryKey: ["stock", "pos", dq, cat],
    queryFn: () => api<Page<StockItem>>(`/stock${qs({ q: dq, category: cat === "Semua" ? null : cat, size: SHOW })}`),
    placeholderData: keepPreviousData,
  });
  const products = stock.data?.items ?? [];

  const change = (p: StockItem, d: number) => {
    key.current = newKey();
    setCart((c) => {
      const qty = (c[p.id]?.qty ?? 0) + d;
      const n = { ...c };
      if (qty <= 0) delete n[p.id];
      else n[p.id] = { p, qty };
      return n;
    });
  };
  // Alat scan barcode bekerja seperti keyboard: mengetik kode lalu menekan Enter.
  const searchRef = useRef<HTMLInputElement>(null);
  const [scanning, setScanning] = useState(false);
  const scan = async (raw: string) => {
    const code = raw.trim();
    if (!code || scanning) return;
    setScanning(true);
    try {
      const p = await api<StockItem>(`/stock/barcode/${encodeURIComponent(code)}`);
      change(p, 1);
      setQ("");
      toast(`${p.name} masuk keranjang.`);
    } catch (e) {
      // Bukan barcode terdaftar: biarkan teks tetap menjadi kata kunci pencarian biasa.
      if (e instanceof ApiError && e.status === 404) toast(`${e.message} Cari dengan nama produk.`, "err");
      else toast(e instanceof Error ? e.message : "Gagal membaca barcode.", "err");
    } finally {
      setScanning(false);
      searchRef.current?.focus();
    }
  };

  const lines = Object.values(cart);
  const total = lines.reduce((a, l) => a + l.qty * Number(l.p.price), 0);
  const count = lines.reduce((a, l) => a + l.qty, 0);

  // HP: bar keranjang melayang disembunyikan saat kartu keranjang sudah terlihat di layar.
  const cartRef = useRef<HTMLDivElement>(null);
  const [cartVisible, setCartVisible] = useState(false);
  useEffect(() => {
    const el = cartRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => setCartVisible(e.isIntersecting), { threshold: 0.15 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const pay = useMutation({
    mutationFn: () =>
      api<SaleOut>("/sales", {
        body: { items: lines.map((l) => ({ product_id: l.p.id, qty: l.qty })) },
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
          <div style={{ position: "relative" }}>
            <span style={{ position: "absolute", left: 16, top: "50%", transform: "translateY(-50%)", color: "var(--mu)", display: "flex" }}>
              <Icon name="scan" size={20} />
            </span>
            <input className="in" ref={searchRef} autoFocus aria-label="Cari produk atau scan barcode"
              placeholder="Scan barcode, atau ketik nama produk" style={{ borderRadius: 999, paddingLeft: 46 }}
              value={q} onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scan(q); } }} />
          </div>
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <CategoryPicker cats={cats.data ?? []} value={cat} onChange={setCat} />
            {stock.data && (
              <span className="sub" style={{ margin: 0 }}>
                {stock.data.total > SHOW
                  ? `Menampilkan ${SHOW} dari ${stock.data.total.toLocaleString("id-ID")} produk. Ketik nama atau kode untuk mencari.`
                  : `${stock.data.total.toLocaleString("id-ID")} produk`}
              </span>
            )}
          </div>
          {stock.isLoading ? <Loading what="produk" /> : stock.isError ? <ErrorBox error={stock.error} /> : (
            <div className="pg">
              {products.map((p) => {
                const [tone] = statusChip(p);
                return (
                  <div className="pc" key={p.id}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <Bubble name="pkg" bg="#DCFCE7" fg="#166534" />
                      <Chip tone={tone}>{p.current_stock < 0 ? `Minus ${p.current_stock}` : `${p.current_stock} pcs`}</Chip>
                    </div>
                    <div>
                      <div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{p.barcode ?? p.sku}</div>
                      <b>{p.name}</b>
                    </div>
                    <div className="pc-foot">
                      <span className="mono" style={{ fontWeight: 600, color: "var(--gt)" }}>{rp(p.price)}</span>
                      <button className="add" aria-label={`Tambah ${p.name}`} disabled={pay.isPending}
                        onClick={() => change(p, 1)}>+</button>
                    </div>
                  </div>
                );
              })}
              {!products.length && <div className="sub">Produk tidak ditemukan.</div>}
            </div>
          )}
        </div>

        <div className="card" id="keranjang" ref={cartRef}>
          <h2 style={{ fontSize: 18, marginBottom: 12 }}>Keranjang</h2>
          {lines.length ? lines.map(({ p, qty }) => (
            <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderTop: "1px solid var(--bd)" }}>
              <div style={{ flex: 1 }}>
                <b>{p.name}</b>
                <div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{rp(p.price)}</div>
              </div>
              <button className="btn" style={{ minHeight: 36, padding: "0 12px" }} aria-label={`Kurangi ${p.name}`}
                disabled={pay.isPending} onClick={() => change(p, -1)}>-</button>
              <b className="mono">{qty}</b>
              <button className="btn" style={{ minHeight: 36, padding: "0 12px" }} aria-label={`Tambah satu ${p.name}`}
                disabled={pay.isPending} onClick={() => change(p, 1)}>+</button>
            </div>
          )) : <div className="sub" style={{ padding: "12px 0" }}>Keranjang masih kosong.</div>}
          <div style={{ background: "var(--gb)", color: "var(--gf)", borderRadius: 12, padding: 16, display: "flex", justifyContent: "space-between", alignItems: "baseline", margin: "14px 0" }}>
            <span>Total</span>
            <b className="mono" style={{ fontSize: 24 }}>{rp(total)}</b>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <button className="btn p" disabled={pay.isPending || !lines.length} onClick={() => pay.mutate()}>
              {pay.isPending ? "Memproses..." : "Proses pembayaran"}
            </button>
            <button className="btn" disabled={pay.isPending || !lines.length}
              onClick={() => { setCart({}); key.current = newKey(); }}>Batalkan</button>
          </div>
          <div className="sub" style={{ fontSize: 13, marginTop: 12 }}>
            Transaksi gagal atau ganda tidak mengubah stok. Penjualan yang membuat stok minus tetap diproses dan
            ditandai merah.
          </div>
        </div>
      </div>
      {lines.length > 0 && !cartVisible && (
        <button className="cart-fab" onClick={() => cartRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>
          <span>
            <b>{count} barang</b>
            <span className="mono" style={{ marginLeft: 10 }}>{rp(total)}</span>
          </span>
          <span style={{ fontWeight: 600 }}>Lihat keranjang ›</span>
        </button>
      )}
    </>
  );
}
