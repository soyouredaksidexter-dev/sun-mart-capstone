export const rp = (n: number | string): string => "Rp " + Math.round(Number(n)).toLocaleString("id-ID");

/** Waktu ditampilkan dalam WIB, format prototipe: "27 Nov 16.40". */
export function wib(iso: string): string {
  const d = new Date(iso);
  const date = d.toLocaleDateString("id-ID", { day: "2-digit", month: "short", timeZone: "Asia/Jakarta" });
  const time = d
    .toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta", hour12: false })
    .replace(":", ".");
  return `${date} ${time}`;
}

export const TYPE_LABEL = {
  SALE: "Penjualan",
  GOODS_IN: "Barang masuk",
  GOODS_OUT: "Barang keluar",
  ADJUSTMENT: "Penyesuaian",
  INITIAL: "Stok awal",
} as const;

export const ROLE_LABEL = { kasir: "Kasir", pengelola_stok: "Pengelola stok", pemilik: "Pemilik" } as const;

/** Kunci unik per transaksi untuk header Idempotency-Key. */
export function newKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function todayWib(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Jakarta" });
}
