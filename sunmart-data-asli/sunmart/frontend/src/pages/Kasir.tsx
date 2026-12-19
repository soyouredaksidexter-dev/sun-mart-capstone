import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Bubble, CategoryPicker, Chip, ErrorBox, Head, Icon, Loading, useDebounced, useToast } from "../components/ui";
import { ApiError, api, qs } from "../lib/api";
import { newKey, rp } from "../lib/format";
import type { Page, PaymentMethod, SaleOut, StockItem } from "../lib/types";
import { statusChip } from "./Stok";

/** Keranjang menyimpan produknya sendiri, jadi tetap utuh walau hasil pencarian berganti. */
type Cart = Record<number, { p: StockItem; qty: number }>;
type Step = "pilih" | "bayar" | "selesai";
const SHOW = 60;

/** Pecahan uang yang umum, untuk tombol nominal cepat (selalu >= total). */
function quickCash(total: number): number[] {
  const out = new Set<number>();
  for (const step of [1000, 5000, 10000, 50000, 100000]) {
    const v = Math.ceil(total / step) * step;
    if (v > total) out.add(v);
  }
  return [...out].sort((a, b) => a - b).slice(0, 4);
}

export function Kasir() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("Semua");
  const [cart, setCart] = useState<Cart>({});
  const [step, setStep] = useState<Step>("pilih");
  const [method, setMethod] = useState<PaymentMethod>("TUNAI");
  const [cash, setCash] = useState(""); // uang diterima, hanya angka
  const [done, setDone] = useState<SaleOut | null>(null);
  const [qrisOk, setQrisOk] = useState(true);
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

  const paid = Number(cash || 0);
  const short = method === "TUNAI" ? Math.max(0, total - paid) : 0;
  const pay = useMutation({
    mutationFn: () =>
      api<SaleOut>("/sales", {
        body: {
          items: lines.map((l) => ({ product_id: l.p.id, qty: l.qty })),
          payment_method: method,
          amount_paid: method === "TUNAI" ? paid : null,
        },
        headers: { "Idempotency-Key": key.current },
      }),
    onSuccess: (sale) => {
      setDone(sale);
      setStep("selesai");
      setCart({});
      key.current = newKey();
    },
    onError: (e) => {
      const msg = e instanceof ApiError ? e.message : "Transaksi gagal.";
      toast(`${msg} Stok tidak berubah.`, "err");
      // Gagal karena aturan bisnis: keranjang perlu diubah, jadi siapkan key baru.
      if (e instanceof ApiError && e.status !== 0) key.current = newKey();
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["stock"] }),
  });

  const newSale = () => {
    setDone(null); setCash(""); setMethod("TUNAI"); setStep("pilih"); setQ("");
    setTimeout(() => searchRef.current?.focus(), 50);
  };
  const toPayment = () => { setCash(""); setStep("bayar"); window.scrollTo({ top: 0 }); };

  // ------------------------------------------------------------ 3. selesai
  if (step === "selesai" && done) {
    const time = new Date(done.created_at).toLocaleString("id-ID", { timeZone: "Asia/Jakarta", dateStyle: "medium", timeStyle: "short" });
    return (
      <>
        <div className="card receipt" style={{ maxWidth: 520, width: "100%", margin: "0 auto", textAlign: "center" }}>
          <div className="done-ic no-print"><Icon name="ok" size={40} /></div>
          <h1 style={{ fontSize: 26, marginBottom: 4 }}>Pembayaran berhasil</h1>
          <div className="sub" style={{ marginBottom: 18 }}>Transaksi #{done.id} · {time} · Kasir {done.cashier}</div>
          <div style={{ textAlign: "left" }}>
            {done.items.map((i) => (
              <div className="rcpt-row" key={i.product_id} style={{ borderTop: "1px solid var(--bd)" }}>
                <span>{i.name}<div className="sub mono" style={{ fontSize: 12 }}>{i.qty} × {rp(i.unit_price)}</div></span>
                <span className="mono">{rp(i.subtotal)}</span>
              </div>
            ))}
            <div className="rcpt-row" style={{ borderTop: "2px solid var(--bd)", marginTop: 6, paddingTop: 10, fontSize: 18 }}>
              <b>Total</b><b className="mono">{rp(done.total)}</b>
            </div>
            <div className="rcpt-row"><span>Metode</span><b>{done.payment_method === "QRIS" ? "QRIS" : "Tunai"}</b></div>
            {done.payment_method === "TUNAI" && <>
              <div className="rcpt-row"><span>Uang diterima</span><span className="mono">{rp(done.amount_paid ?? done.total)}</span></div>
              <div className="rcpt-row" style={{ fontSize: 20, color: "var(--gt)" }}><b>Kembalian</b><b className="mono">{rp(done.change_amount ?? 0)}</b></div>
            </>}
          </div>
          {done.warnings.length > 0 && (
            <div className="no-print" style={{ marginTop: 14, textAlign: "left" }}>
              {done.warnings.map((w) => <div key={w}><Chip tone="r">{w}</Chip></div>)}
            </div>
          )}
          <div className="no-print" style={{ display: "flex", gap: 10, marginTop: 22 }}>
            <button className="btn" style={{ flex: 1 }} onClick={() => window.print()}><Icon name="print" size={18} />Cetak struk</button>
            <button className="btn p" style={{ flex: 2 }} autoFocus onClick={newSale}><Icon name="cart" size={18} />Transaksi baru</button>
          </div>
        </div>
      </>
    );
  }

  // ------------------------------------------------------------ 2. pembayaran
  if (step === "bayar") {
    const busy = pay.isPending;
    return (
      <>
        <Head title="Pembayaran" sub="Periksa pesanan, pilih metode bayar, lalu selesaikan transaksi." />
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(340px,1fr))", gap: 24, alignItems: "start" }}>
          <div className="card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h2 style={{ fontSize: 18 }}>Pesanan ({count} barang)</h2>
              <button className="btn" style={{ minHeight: 36, padding: "0 12px" }} disabled={busy} onClick={() => setStep("pilih")}>
                <Icon name="back" size={16} />Tambah produk
              </button>
            </div>
            {lines.map(({ p, qty }) => (
              <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderTop: "1px solid var(--bd)" }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <b>{p.name}</b>
                  <div className="mono sub" style={{ fontSize: 12 }}>{rp(p.price)} × {qty} = {rp(Number(p.price) * qty)}</div>
                </div>
                <button className="btn" style={{ minHeight: 34, padding: "0 11px" }} aria-label={`Kurangi ${p.name}`} disabled={busy} onClick={() => change(p, -1)}>-</button>
                <b className="mono">{qty}</b>
                <button className="btn" style={{ minHeight: 34, padding: "0 11px" }} aria-label={`Tambah satu ${p.name}`} disabled={busy} onClick={() => change(p, 1)}>+</button>
                <button className="btn" style={{ minHeight: 34, padding: "0 10px", fontSize: 13 }} disabled={busy} onClick={() => change(p, -qty)}>Hapus</button>
              </div>
            ))}
            {!lines.length && <div className="sub">Pesanan kosong. <button className="btn" onClick={() => setStep("pilih")}>Pilih produk</button></div>}
            <div style={{ background: "var(--gb)", color: "var(--gf)", borderRadius: 12, padding: 16, display: "flex", justifyContent: "space-between", alignItems: "baseline", marginTop: 14 }}>
              <span>Total bayar</span>
              <b className="mono" style={{ fontSize: 28 }}>{rp(total)}</b>
            </div>
          </div>

          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <h2 style={{ fontSize: 18 }}>Metode pembayaran</h2>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              {([["TUNAI", "Tunai", "cash", "Uang kertas/koin"], ["QRIS", "QRIS", "qr", "Scan QR toko"]] as const).map(([m, label, ic, sub]) => (
                <button key={m} className="pay-opt" aria-pressed={method === m} disabled={busy} onClick={() => setMethod(m)}>
                  <Bubble name={ic} bg={method === m ? "#DCFCE7" : "#F3F4F6"} fg={method === m ? "#166534" : "#4B5563"} />
                  <span><b style={{ display: "block" }}>{label}</b><span className="sub" style={{ fontSize: 13 }}>{sub}</span></span>
                </button>
              ))}
            </div>

            {method === "TUNAI" ? (
              <form style={{ display: "flex", flexDirection: "column", gap: 12 }}
                onSubmit={(e) => { e.preventDefault(); if (lines.length && !short && !busy) pay.mutate(); }}>
                <div>
                  <label htmlFor="cash">Uang diterima</label>
                  <input className="in mono cash-in" id="cash" inputMode="numeric" autoFocus placeholder="0"
                    value={cash ? Number(cash).toLocaleString("id-ID") : ""}
                    onChange={(e) => setCash(e.target.value.replace(/\D/g, "").slice(0, 10))} />
                </div>
                <div className="nom">
                  <button type="button" className="btn" onClick={() => setCash(String(total))}>Uang pas</button>
                  {quickCash(total).map((v) => <button type="button" key={v} className="btn mono" onClick={() => setCash(String(v))}>{rp(v)}</button>)}
                </div>
                <div className="rcpt-row" style={{ fontSize: 20, color: short ? "var(--rf)" : "var(--gt)", borderTop: "1px solid var(--bd)", paddingTop: 12 }}>
                  <b>{short ? "Kurang" : "Kembalian"}</b>
                  <b className="mono">{rp(short || Math.max(0, paid - total))}</b>
                </div>
                <button className="btn p" style={{ minHeight: 54, fontSize: 17 }} disabled={busy || !lines.length || short > 0 || !cash}>
                  {busy ? "Memproses..." : `Bayar tunai ${rp(total)}`}
                </button>
              </form>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 12, alignItems: "center", textAlign: "center" }}>
                {qrisOk ? (
                  <img src="/qris.png" alt="QRIS Sun Mart" onError={() => setQrisOk(false)}
                    style={{ width: 240, maxWidth: "100%", borderRadius: 12, background: "#fff", padding: 10 }} />
                ) : (
                  <div style={{ width: 240, height: 240, borderRadius: 12, border: "2px dashed var(--bd)", display: "grid", placeItems: "center", padding: 16 }}>
                    <div><Icon name="qr" size={64} /><div className="sub" style={{ fontSize: 12, marginTop: 8 }}>Tunjukkan QRIS toko kepada pembeli</div></div>
                  </div>
                )}
                <div>
                  <div className="sub">Nominal yang harus dibayar</div>
                  <b className="mono" style={{ fontSize: 30 }}>{rp(total)}</b>
                </div>
                <div className="sub" style={{ fontSize: 13 }}>
                  Minta pembeli scan QRIS, lalu pastikan notifikasi pembayaran {rp(total)} sudah masuk sebelum menekan tombol di bawah.
                </div>
                <button className="btn p" style={{ minHeight: 54, fontSize: 17, width: "100%" }} disabled={busy || !lines.length} onClick={() => pay.mutate()}>
                  {busy ? "Memproses..." : "Pembayaran QRIS sudah diterima"}
                </button>
              </div>
            )}
            <button className="btn" disabled={busy} onClick={() => setStep("pilih")}>Kembali</button>
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      <Head title="Kasir" />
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

        <div className="card cart-panel" id="keranjang" ref={cartRef}>
          <h2 style={{ fontSize: 18, marginBottom: 12 }}>Keranjang{count > 0 && <span className="sub" style={{ fontSize: 14, fontWeight: 500 }}> ({count} barang)</span>}</h2>
          <div className="cart-items">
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
          </div>
          <div style={{ background: "var(--gb)", color: "var(--gf)", borderRadius: 12, padding: 16, display: "flex", justifyContent: "space-between", alignItems: "baseline", margin: "14px 0" }}>
            <span>Total</span>
            <b className="mono" style={{ fontSize: 24 }}>{rp(total)}</b>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <button className="btn p" disabled={!lines.length} onClick={toPayment}>
              Lanjut ke pembayaran ›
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
