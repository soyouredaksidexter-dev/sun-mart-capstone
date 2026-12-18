import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Chip, ErrorBox, Head, Icon, Loading, Pager, useDebounced, useToast } from "../components/ui";
import { ApiError, api, qs } from "../lib/api";
import { rp } from "../lib/format";
import type { Category, Page, Product, StockItem } from "../lib/types";

const EMPTY = { barcode: "", name: "", category: "", price: "", initial_stock: "0", min_stock: "10" };
type Active = "aktif" | "nonaktif" | "semua";
const BARCODE = /^[0-9A-Za-z-]{4,32}$/;

/** Cek hasil scan: kosong = belum ada produk dengan barcode ini; selain itu = nama produk pemakainya. */
async function whoUses(code: string): Promise<string | null> {
  try {
    const p = await api<StockItem>(`/stock/barcode/${encodeURIComponent(code)}`);
    return p.name; // cocok ke barcode atau kode produk: keduanya tidak boleh dipakai dua kali
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

export function Produk() {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState(EMPTY);
  const [scanMsg, setScanMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [onlyNoBarcode, setOnlyNoBarcode] = useState(false);
  const [active, setActive] = useState<Active>("aktif");
  const [editing, setEditing] = useState<Product | null>(null);
  const cats = useQuery({ queryKey: ["categories-master", ""], queryFn: () => api<Category[]>("/categories/master") });
  const dq = useDebounced(q);
  const nameRef = useRef<HTMLInputElement>(null);
  const barcodeRef = useRef<HTMLInputElement>(null);
  const list = useQuery({
    queryKey: ["products", dq, page, active],
    queryFn: () => api<Page<Product>>(`/products${qs({ q: dq, page, size: 50, active })}`),
    placeholderData: keepPreviousData,
  });

  const checked = useRef("");
  const checkBarcode = async () => {
    const code = f.barcode.trim();
    if (!code || checked.current === code) return; // Enter lalu pindah kolom: cukup sekali cek
    if (editing && code === editing.barcode) { setScanMsg(null); return; }
    checked.current = code;
    if (!BARCODE.test(code)) {
      setScanMsg({ ok: false, text: "Barcode hanya boleh angka/huruf, 4 sampai 32 karakter." });
      return;
    }
    try {
      const owner = await whoUses(code);
      if (owner && owner !== editing?.name) setScanMsg({ ok: false, text: `Barcode ini sudah dipakai produk ${owner}.` });
      else {
        setScanMsg({ ok: true, text: "Barcode belum terdaftar. Lanjutkan isi data produk." });
        nameRef.current?.focus();
      }
    } catch (e) {
      setScanMsg({ ok: false, text: e instanceof Error ? e.message : "Gagal mengecek barcode." });
    }
  };

  const save = useMutation({
    mutationFn: () =>
      editing
        ? api<Product>(`/products/${editing.id}`, {
          method: "PATCH",
          body: {
            ...(f.barcode.trim() ? { barcode: f.barcode.trim() } : {}),
            name: f.name, category: f.category, price: Number(f.price), min_stock: Number(f.min_stock),
          },
        })
        : api<Product>("/products", {
          body: {
            barcode: f.barcode.trim(), name: f.name, category: f.category, price: Number(f.price),
            initial_stock: Number(f.initial_stock), min_stock: Number(f.min_stock),
          },
        }),
    onSuccess: (p) => {
      toast(editing ? `Perubahan ${p.name} disimpan.` : `Produk ${p.name} ditambahkan (barcode ${p.barcode}).`);
      reset();
      qc.invalidateQueries();
      barcodeRef.current?.focus();
    },
    onError: (e) => toast(e.message, "err"),
  });

  const reset = () => { setF(EMPTY); setEditing(null); setScanMsg(null); checked.current = ""; };
  const startEdit = (p: Product) => {
    setEditing(p);
    setScanMsg(null);
    checked.current = "";
    setF({ barcode: p.barcode ?? "", name: p.name, category: p.category, price: String(Number(p.price)),
      initial_stock: "0", min_stock: String(p.min_stock) });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const field = (k: keyof typeof EMPTY) => ({
    value: f[k],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value }),
  });

  const rows = (list.data?.items ?? []).filter((p) => !onlyNoBarcode || !p.barcode);

  return (
    <>
      <Head title="Data produk" sub="Tambah, ubah, nonaktifkan, dan aktifkan kembali produk. Stok tidak diubah di sini: gunakan barang masuk, barang keluar, atau stock opname." />
      <div className="card" style={editing ? { outline: "2px solid var(--gt)" } : undefined}>
        <h2 style={{ fontSize: 18, marginBottom: 14 }}>{editing ? `Ubah produk: ${editing.name}` : "Tambah produk"}</h2>
        <form
          onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}
          style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))", gap: 14, alignItems: "end" }}
        >
          <div style={{ gridColumn: "1 / -1" }}>
            <label htmlFor="a0">Barcode (UPC/EAN)</label>
            <div style={{ position: "relative" }}>
              <span style={{ position: "absolute", left: 14, top: "50%", transform: "translateY(-50%)", color: "var(--mu)", display: "flex" }}>
                <Icon name="scan" size={20} />
              </span>
              <input className="in mono" id="a0" ref={barcodeRef} required={!editing} autoFocus pattern="[0-9A-Za-z\-]{4,32}"
                title="Barcode 4 sampai 32 karakter angka/huruf" placeholder="Arahkan alat scan ke barcode kemasan"
                style={{ paddingLeft: 44 }} autoComplete="off" value={f.barcode}
                onChange={(e) => { setF({ ...f, barcode: e.target.value }); setScanMsg(null); }}
                // Alat scan mengetik kode lalu menekan Enter: cek barcode, jangan langsung kirim form.
                onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => { if (e.key === "Enter") { e.preventDefault(); checkBarcode(); } }}
                onBlur={checkBarcode} />
            </div>
            <div className="sub" style={{ fontSize: 13, marginTop: 6, color: scanMsg ? (scanMsg.ok ? "var(--gt)" : "var(--rf)") : undefined }}>
              {scanMsg?.text ?? "Klik kolom ini lalu scan. Tanpa alat scan, ketik angka di bawah garis barcode."}
            </div>
          </div>
          <div><label htmlFor="a1">Nama produk</label><input className="in" id="a1" ref={nameRef} required {...field("name")} /></div>
          <div><label htmlFor="a2">Kategori</label>
            <select className="in" id="a2" required value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              <option value="" disabled>Pilih kategori</option>
              {(cats.data ?? []).map((c) => <option key={c.id} value={c.name}>{c.description ? `${c.name} - ${c.description}` : c.name}</option>)}
            </select></div>
          <div><label htmlFor="a3">Harga (Rp)</label><input className="in" id="a3" type="number" min={1} required {...field("price")} /></div>
          {editing
            ? <div><label>Stok sekarang</label><div className="in mono" style={{ display: "flex", alignItems: "center", opacity: 0.7 }}>{editing.current_stock}</div></div>
            : <div><label htmlFor="a4">Stok awal</label><input className="in" id="a4" type="number" min={0} required {...field("initial_stock")} /></div>}
          <div><label htmlFor="a5">Stok minimum</label><input className="in" id="a5" type="number" min={0} required {...field("min_stock")} /></div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn p" type="submit" style={{ flex: 1 }} disabled={save.isPending || (scanMsg !== null && !scanMsg.ok)}>
              <Icon name={editing ? "edit" : "plus"} size={18} />{save.isPending ? "Menyimpan..." : editing ? "Simpan perubahan" : "Simpan produk"}
            </button>
            {editing && <button className="btn" type="button" onClick={reset}>Batal</button>}
          </div>
        </form>
      </div>
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <input className="in" style={{ flex: 1, minWidth: 220 }} placeholder="Cari nama produk, kode, atau barcode"
          aria-label="Cari produk" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <select className="in" style={{ width: "auto" }} aria-label="Status produk" value={active}
          onChange={(e) => { setActive(e.target.value as Active); setPage(1); }}>
          <option value="aktif">Produk aktif</option>
          <option value="nonaktif">Produk nonaktif</option>
          <option value="semua">Semua produk</option>
        </select>
        <label style={{ display: "flex", gap: 8, alignItems: "center", margin: 0, fontWeight: 500 }}>
          <input type="checkbox" checked={onlyNoBarcode} onChange={(e) => setOnlyNoBarcode(e.target.checked)} />
          Hanya yang belum punya barcode (di halaman ini)
        </label>
      </div>
      <div className="card" style={{ padding: 0 }}>
        {list.isLoading ? <div style={{ padding: 24 }}><Loading what="produk" /></div>
          : list.isError ? <div style={{ padding: 24 }}><ErrorBox error={list.error} /></div> : (
          <table>
            <thead><tr><th>PRODUK</th><th>BARCODE</th><th>KATEGORI</th><th className="r">HARGA</th><th className="r">STOK</th><th className="r">STOK MIN</th><th className="r">AKSI</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} style={p.is_active ? undefined : { opacity: 0.6 }}>
                  <td><b>{p.name}</b>{!p.is_active && <> <Chip tone="n">Nonaktif</Chip></>}<div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>Kode {p.sku}</div></td>
                  <td><BarcodeCell p={p} /></td>
                  <td>{p.category}</td>
                  <td className="r mono">{rp(p.price)}</td>
                  <td className="r mono">{p.current_stock}</td>
                  <td className="r mono">{p.min_stock}</td>
                  <td className="r" style={{ whiteSpace: "nowrap" }}>
                    <button className="btn" style={SMALL} onClick={() => startEdit(p)}><Icon name="edit" size={15} />Ubah</button>{" "}
                    <ActiveToggle p={p} />
                  </td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={7} className="sub">Tidak ada produk.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {list.data && <Pager page={page} size={50} total={list.data.total} onPage={setPage} />}
    </>
  );
}

/** Barcode di tabel; produk lama tanpa barcode bisa langsung di-scan dan disimpan di sini. */
function BarcodeCell({ p }: { p: Product }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [code, setCode] = useState(p.barcode ?? "");
  const save = useMutation({
    mutationFn: () => api<Product>(`/products/${p.id}`, { method: "PATCH", body: { barcode: code.trim() } }),
    onSuccess: (r) => { setEditing(false); toast(`Barcode ${r.barcode} disimpan untuk ${r.name}.`); qc.invalidateQueries(); },
    onError: (e) => toast(e.message, "err"),
  });

  if (!editing)
    return p.barcode ? (
      <span className="mono" style={{ cursor: "pointer" }} title="Klik untuk mengganti barcode"
        onClick={() => { setCode(p.barcode ?? ""); setEditing(true); }}>{p.barcode}</span>
    ) : (
      <button className="btn" style={{ minHeight: 34, padding: "0 12px", fontSize: 13 }} onClick={() => setEditing(true)}>
        <Icon name="scan" size={16} />Isi barcode
      </button>
    );

  return (
    <form style={{ display: "flex", gap: 6 }} onSubmit={(e) => { e.preventDefault(); if (BARCODE.test(code.trim())) save.mutate(); else toast("Barcode tidak valid.", "err"); }}>
      <input className="in mono" autoFocus style={{ minHeight: 34, width: 160, fontSize: 13 }} placeholder="Scan di sini"
        aria-label={`Barcode ${p.name}`} value={code} onChange={(e) => setCode(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") setEditing(false); }} />
      <button className="btn p" style={{ minHeight: 34, padding: "0 10px", fontSize: 13 }} disabled={save.isPending}>Simpan</button>
      <button type="button" className="btn" style={{ minHeight: 34, padding: "0 10px", fontSize: 13 }} onClick={() => setEditing(false)}>Batal</button>
    </form>
  );
}

const SMALL = { minHeight: 34, padding: "0 12px", fontSize: 13 };

/** Hapus = nonaktifkan (riwayat stok tetap ada). Klik dua kali untuk memastikan. */
function ActiveToggle({ p }: { p: Product }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const m = useMutation({
    mutationFn: () => (p.is_active
      ? api<Product>(`/products/${p.id}`, { method: "DELETE" })
      : api<Product>(`/products/${p.id}`, { method: "PATCH", body: { is_active: true } })),
    onSuccess: (r) => {
      toast(r.is_active ? `${r.name} diaktifkan kembali.` : `${r.name} dinonaktifkan. Riwayat stoknya tetap tersimpan.`);
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
    onSettled: () => setConfirm(false),
  });
  if (!p.is_active)
    return <button className="btn" style={SMALL} disabled={m.isPending} onClick={() => m.mutate()}>Aktifkan</button>;
  return (
    <button className="btn" style={{ ...SMALL, color: "var(--rf)" }} disabled={m.isPending}
      title="Produk hilang dari kasir dan daftar stok; bisa diaktifkan lagi"
      onClick={() => (confirm ? m.mutate() : setConfirm(true))} onBlur={() => setConfirm(false)}>
      {confirm ? "Yakin hapus?" : "Hapus"}
    </button>
  );
}
