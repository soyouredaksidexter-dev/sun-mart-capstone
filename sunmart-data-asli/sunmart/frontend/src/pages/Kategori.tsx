import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ErrorBox, Head, Icon, Loading, useDebounced, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import type { Category } from "../lib/types";

/** Master kategori: tambah, ubah (nama ikut berubah di semua produknya), hapus bila tidak dipakai. */
export function Kategori() {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [form, setForm] = useState({ name: "", description: "" });
  const list = useQuery({
    queryKey: ["categories-master", dq],
    queryFn: () => api<Category[]>(`/categories/master${qs({ q: dq })}`),
  });
  const add = useMutation({
    mutationFn: () => api<Category>("/categories", { body: { name: form.name, description: form.description || null } }),
    onSuccess: (c) => { toast(`Kategori ${c.name} ditambahkan.`); setForm({ name: "", description: "" }); qc.invalidateQueries(); },
    onError: (e) => toast(e.message, "err"),
  });
  const rows = list.data ?? [];

  return (
    <>
      <Head title="Kategori" sub="Master kategori produk. Mengganti nama kategori otomatis mengganti kategori semua produknya." />
      <div className="card">
        <h2 style={{ fontSize: 18, marginBottom: 14 }}>Tambah kategori</h2>
        <form onSubmit={(e: FormEvent) => { e.preventDefault(); add.mutate(); }}
          style={{ display: "grid", gridTemplateColumns: "minmax(160px,1fr) minmax(220px,2fr) auto", gap: 14, alignItems: "end" }}>
          <div><label htmlFor="k1">Nama kategori</label>
            <input className="in" id="k1" required maxLength={60} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div><label htmlFor="k2">Keterangan (opsional)</label>
            <input className="in" id="k2" maxLength={200} placeholder="mis. GRM = Garam" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
          <button className="btn p" disabled={add.isPending}><Icon name="plus" size={18} />Simpan</button>
        </form>
      </div>
      <input className="in" placeholder="Cari kategori" aria-label="Cari kategori" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="card" style={{ padding: 0 }}>
        {list.isLoading ? <div style={{ padding: 24 }}><Loading what="kategori" /></div>
          : list.isError ? <div style={{ padding: 24 }}><ErrorBox error={list.error} /></div> : (
          <table>
            <thead><tr><th>KATEGORI</th><th>KETERANGAN</th><th className="r">PRODUK AKTIF</th><th className="r">TOTAL PRODUK</th><th className="r">AKSI</th></tr></thead>
            <tbody>
              {rows.map((c) => <Row key={c.id} c={c} />)}
              {!rows.length && <tr><td colSpan={5} className="sub">Tidak ada kategori.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      <div className="sub">{rows.length.toLocaleString("id-ID")} kategori.</div>
    </>
  );
}

function Row({ c }: { c: Category }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [edit, setEdit] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [f, setF] = useState({ name: c.name, description: c.description ?? "" });
  const save = useMutation({
    mutationFn: () => api<Category>(`/categories/${c.id}`, { method: "PATCH", body: { name: f.name, description: f.description } }),
    onSuccess: (r) => { setEdit(false); toast(`Kategori ${r.name} disimpan (${r.product_count} produk ikut diperbarui).`); qc.invalidateQueries(); },
    onError: (e) => toast(e.message, "err"),
  });
  const del = useMutation({
    mutationFn: () => api<void>(`/categories/${c.id}`, { method: "DELETE" }),
    onSuccess: () => { toast(`Kategori ${c.name} dihapus.`); qc.invalidateQueries(); },
    onError: (e) => { setConfirm(false); toast(e.message, "err"); },
  });
  const small = { minHeight: 34, padding: "0 12px", fontSize: 13 };

  if (edit)
    return (
      <tr>
        <td><input className="in" style={{ minHeight: 36 }} aria-label="Nama kategori" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></td>
        <td><input className="in" style={{ minHeight: 36 }} aria-label="Keterangan" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></td>
        <td className="r mono">{c.active_product_count}</td>
        <td className="r mono">{c.product_count}</td>
        <td className="r" style={{ whiteSpace: "nowrap" }}>
          <button className="btn p" style={small} disabled={save.isPending || !f.name.trim()} onClick={() => save.mutate()}>Simpan</button>{" "}
          <button className="btn" style={small} onClick={() => { setEdit(false); setF({ name: c.name, description: c.description ?? "" }); }}>Batal</button>
        </td>
      </tr>
    );
  return (
    <tr>
      <td><b>{c.name}</b></td>
      <td className="sub">{c.description ?? "-"}</td>
      <td className="r mono">{c.active_product_count}</td>
      <td className="r mono">{c.product_count}</td>
      <td className="r" style={{ whiteSpace: "nowrap" }}>
        <button className="btn" style={small} onClick={() => setEdit(true)}><Icon name="edit" size={15} />Ubah</button>{" "}
        <button className="btn" style={{ ...small, color: c.product_count ? undefined : "var(--rf)" }}
          disabled={c.product_count > 0 || del.isPending}
          title={c.product_count ? "Masih dipakai produk; pindahkan produknya dulu" : "Hapus kategori"}
          onClick={() => (confirm ? del.mutate() : setConfirm(true))} onBlur={() => setConfirm(false)}>
          {confirm ? "Yakin hapus?" : "Hapus"}
        </button>
      </td>
    </tr>
  );
}
