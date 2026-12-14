import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ErrorBox, Head, Icon, Loading, Pager, useDebounced, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { rp } from "../lib/format";
import type { Page, Product } from "../lib/types";

const EMPTY = { name: "", category: "Sembako", price: "", initial_stock: "0", min_stock: "10" };

export function Produk() {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState(EMPTY);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const dq = useDebounced(q);
  const list = useQuery({
    queryKey: ["products", dq, page],
    queryFn: () => api<Page<Product>>(`/products${qs({ q: dq, page, size: 50 })}`),
    placeholderData: keepPreviousData,
  });

  const save = useMutation({
    mutationFn: () =>
      api<Product>("/products", {
        body: {
          name: f.name, category: f.category, price: Number(f.price),
          initial_stock: Number(f.initial_stock), min_stock: Number(f.min_stock),
        },
      }),
    onSuccess: (p) => {
      setF(EMPTY);
      toast(`Produk ${p.name} ditambahkan (${p.sku}).`);
      qc.invalidateQueries();
    },
    onError: (e) => toast(e.message, "err"),
  });

  const field = (k: keyof typeof EMPTY) => ({
    value: f[k],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value }),
  });

  return (
    <>
      <Head title="Data produk" sub="Nama, kategori, harga, stok awal, dan batas stok minimum." />
      <div className="card">
        <h2 style={{ fontSize: 18, marginBottom: 14 }}>Tambah produk</h2>
        <form
          onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}
          style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))", gap: 14, alignItems: "end" }}
        >
          <div><label htmlFor="a1">Nama produk</label><input className="in" id="a1" required {...field("name")} /></div>
          <div><label htmlFor="a2">Kategori</label><input className="in" id="a2" required {...field("category")} /></div>
          <div><label htmlFor="a3">Harga (Rp)</label><input className="in" id="a3" type="number" min={1} required {...field("price")} /></div>
          <div><label htmlFor="a4">Stok awal</label><input className="in" id="a4" type="number" min={0} required {...field("initial_stock")} /></div>
          <div><label htmlFor="a5">Stok minimum</label><input className="in" id="a5" type="number" min={0} required {...field("min_stock")} /></div>
          <button className="btn p" type="submit" disabled={save.isPending}>
            <Icon name="plus" size={18} />{save.isPending ? "Menyimpan..." : "Simpan produk"}
          </button>
        </form>
      </div>
      <input className="in" placeholder="Cari nama produk atau kode" aria-label="Cari produk" value={q}
        onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      <div className="card" style={{ padding: 0 }}>
        {list.isLoading ? <div style={{ padding: 24 }}><Loading what="produk" /></div>
          : list.isError ? <div style={{ padding: 24 }}><ErrorBox error={list.error} /></div> : (
          <table>
            <thead><tr><th>PRODUK</th><th>KATEGORI</th><th className="r">HARGA</th><th className="r">STOK</th><th className="r">STOK MIN</th></tr></thead>
            <tbody>
              {list.data!.items.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.name}</b><div className="mono" style={{ fontSize: 12, color: "var(--mu)" }}>{p.sku}</div></td>
                  <td>{p.category}</td>
                  <td className="r mono">{rp(p.price)}</td>
                  <td className="r mono">{p.current_stock}</td>
                  <td className="r mono">{p.min_stock}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {list.data && <Pager page={page} size={50} total={list.data.total} onPage={setPage} />}
    </>
  );
}
