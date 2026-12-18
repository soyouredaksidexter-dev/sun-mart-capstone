import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, ErrorBox, Head, Icon, Loading, useToast, type Tone } from "../components/ui";
import { api, download, qs } from "../lib/api";
import { TYPE_LABEL, wib } from "../lib/format";
import type { Movement, MovementType, Page } from "../lib/types";

const TYPES: ("" | MovementType)[] = ["", "SALE", "GOODS_IN", "GOODS_OUT", "ADJUSTMENT", "INITIAL"];
const TONE: Record<MovementType, Tone> = { SALE: "a", GOODS_IN: "g", GOODS_OUT: "r", ADJUSTMENT: "n", INITIAL: "n" };
const SIZE = 50;

/** Tombol "Unduh transkrip": benar-benar mengunduh CSV dari API dengan filter yang sama. */
export function DownloadButton({ variant = "p", filter = {} }: { variant?: "p" | "w"; filter?: Record<string, string> }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <button className={`btn ${variant}`} disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        await download(`/reports/movements.csv${qs(filter)}`, "sunmart-riwayat.csv");
        toast("Transkrip riwayat stok diunduh.");
      } catch (e) {
        toast(e instanceof Error ? e.message : "Gagal mengunduh.", "err");
      } finally {
        setBusy(false);
      }
    }}>
      <Icon name="dl" size={18} />{busy ? "Mengunduh..." : "Unduh transkrip"}
    </button>
  );
}

export function Riwayat() {
  const [type, setType] = useState<"" | MovementType>("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const filter = { type, from, to };
  const q = useQuery({
    queryKey: ["movements", filter, page],
    queryFn: () => api<Page<Movement>>(`/movements${qs({ ...filter, page, size: SIZE })}`),
    placeholderData: keepPreviousData,
  });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / SIZE)) : 1;
  const set = (fn: () => void) => { fn(); setPage(1); };

  return (
    <>
      <Head
        title="Riwayat dan transkrip"
        sub="Setiap pergerakan stok tercatat: jenis, jumlah, waktu, dan pengguna."
        actions={
          <>
            <select className="in" style={{ width: "auto" }} aria-label="Filter jenis" value={type}
              onChange={(e) => set(() => setType(e.target.value as "" | MovementType))}>
              {TYPES.map((t) => <option key={t} value={t}>{t ? TYPE_LABEL[t] : "Semua"}</option>)}
            </select>
            <input className="in" style={{ width: "auto" }} type="date" aria-label="Dari tanggal" value={from}
              onChange={(e) => set(() => setFrom(e.target.value))} />
            <input className="in" style={{ width: "auto" }} type="date" aria-label="Sampai tanggal" value={to}
              onChange={(e) => set(() => setTo(e.target.value))} />
            <DownloadButton filter={filter} />
          </>
        }
      />
      <div className="card" style={{ padding: 0 }}>
        {q.isLoading ? <div style={{ padding: 24 }}><Loading what="riwayat" /></div>
          : q.isError ? <div style={{ padding: 24 }}><ErrorBox error={q.error} /></div> : (
          <table>
            <thead><tr><th>WAKTU</th><th>JENIS</th><th>PRODUK</th><th className="r">JUMLAH</th><th className="r">STOK SESUDAH</th><th>PENGGUNA</th><th>CATATAN</th></tr></thead>
            <tbody>
              {q.data!.items.map((m) => (
                <tr key={m.id}>
                  <td className="mono" style={{ whiteSpace: "nowrap" }}>{wib(m.created_at)}</td>
                  <td><Chip tone={TONE[m.type]}>{TYPE_LABEL[m.type]}</Chip></td>
                  <td style={{ minWidth: 200 }}>{m.product_name}</td>
                  <td className="r mono">{m.quantity_change > 0 ? "+" : ""}{m.quantity_change}</td>
                  <td className="r mono" style={m.stock_after < 0 ? { color: "var(--rf)", fontWeight: 600 } : undefined}>{m.stock_after}</td>
                  <td>{m.user}</td>
                  <td style={{ minWidth: 220, maxWidth: 320 }} className="sub">{m.note}</td>
                </tr>
              ))}
              {!q.data!.items.length && <tr><td colSpan={7}>Tidak ada riwayat untuk filter ini.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {q.data && q.data.total > SIZE && (
        <div style={{ display: "flex", gap: 12, alignItems: "center", justifyContent: "flex-end" }}>
          <span className="sub" style={{ margin: 0 }}>Halaman {page} dari {pages} ({q.data.total} baris)</span>
          <button className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>Sebelumnya</button>
          <button className="btn" disabled={page >= pages} onClick={() => setPage(page + 1)}>Berikutnya</button>
        </div>
      )}
    </>
  );
}
