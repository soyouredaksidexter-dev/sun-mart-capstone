# Sun Mart – POS dan Manajemen Inventaris (prototipe)

Prototipe MVP capstone untuk UMKM retail (sembako, rumah tangga, obat).
**Ini prototipe untuk demo dan validasi, bukan sistem siap produksi.**

> Status: **Fase 4 selesai**. Backend dan antarmuka React lengkap; semua data dari API.
> Fase 5 (integrasi, tes alur utama) dan Fase 6 (dokumentasi akhir) menyusul.
> README lengkap (alur demo, metode forecasting, batasan) ditulis di Fase 6.

## Struktur

```
backend/    FastAPI + SQLAlchemy 2 + Alembic (Python 3.12)
  app/        config, db, models, security, seed, main
  alembic/    migrasi (0001_initial)
  tests/      pytest (memakai database sunmart_test)
frontend/   React + Vite + TypeScript + Tailwind + TanStack Query
docker-compose.yml   db (Postgres 16), api, web
.env.example
```

## Menjalankan

```bash
cp .env.example .env
docker compose up --build          # migrasi berjalan otomatis saat api start
docker compose exec api python -m app.seed          # isi data demo
docker compose exec api python -m app.seed --reset  # kosongkan lalu isi ulang (dev saja)
docker compose exec api pytest     # tes backend
```

- Web: http://localhost:5173
- API docs (OpenAPI): http://localhost:8000/api/docs

## Antarmuka (frontend)

Port dari prototipe HTML ke React + TypeScript + TanStack Query + React Router.
Login dengan username/password; menu mengikuti peran dari token. Kartu akun demo di
halaman masuk hanya mengisi form.

| Peran | Menu |
|---|---|
| Kasir | Kasir (POS), Stok terkini |
| Pengelola stok | Dashboard, Data produk, Barang masuk, Stok terkini, Stock opname (+ penyesuaian), Riwayat dan transkrip |
| Pemilik | Dashboard, Rekomendasi restock, Riwayat dan transkrip, Stok terkini (hanya melihat) |

- **Kasir**: satu `Idempotency-Key` per isi keranjang. Bila koneksi putus lalu dibayar ulang,
  key yang sama dipakai sehingga stok tidak berkurang dua kali. Tombol nonaktif selama proses.
- **Unduh transkrip** mengunduh CSV dari API dengan filter jenis dan tanggal yang sedang dipilih.
- Membuka halaman di luar peran lewat URL akan dialihkan; backend tetap menolak dengan 403.
- Dark mode mengikuti pengaturan sistem; di layar kecil sidebar menjadi bar atas.

## Endpoint (prefix `/api`, dokumentasi lengkap di `/api/docs`)

| Endpoint | Kasir | Pengelola stok | Pemilik |
|---|:-:|:-:|:-:|
| `POST /auth/login`, `GET /auth/me` | ✓ | ✓ | ✓ |
| `GET /stock`, `GET /categories` (stok terkini + status) | ✓ | ✓ | ✓ |
| `POST /sales` (header `Idempotency-Key` wajib) | ✓ | – | – |
| `GET/POST /products`, `PATCH /products/{id}` | – | ✓ | – |
| `POST /goods-receipts` | – | ✓ | – |
| `POST /opnames`, `GET /opnames/{id}` | – | ✓ | – |
| `POST /adjustments` | – | ✓ | – |
| `GET /movements` (filter produk, jenis, `from`, `to`; paginasi) | – | ✓ | ✓ (lihat) |
| `POST /imports/{products,sales,stock}` (CSV IPOS) | – | ✓ | – |
| `GET /dashboard` | – | ✓ | ✓ |
| `GET /restock-recommendations` (filter `priority`) | – | ✓ | ✓ |
| `GET /reports/movements.csv` (filter sama dengan `/movements`) | – | ✓ | ✓ |

Akses yang tidak diizinkan mendapat **403** dari backend. Pemilik mendapat 403 di semua
endpoint tulis (dites otomatis untuk setiap endpoint tulis yang ada).

## Aturan stok (dijaga di backend)

- Semua perubahan stok hanya lewat `app/services/stock.py`: satu transaksi per aksi,
  baris produk dikunci `SELECT ... FOR UPDATE`, setiap perubahan menulis satu baris riwayat.
- **Penjualan idempoten**: request ulang dengan `Idempotency-Key` sama mengembalikan hasil
  yang sama (HTTP 200 + header `Idempotent-Replayed: true`) tanpa mengurangi stok lagi,
  termasuk bila dua request dikirim bersamaan.
- **Transaksi gagal** (produk tidak ada/tidak aktif, stok kurang saat stok minus dimatikan)
  dibatalkan penuh. Hanya baris `sales` berstatus FAILED + alasannya yang disimpan.
- **Stock opname** mencatat selisih (fisik − sistem) tanpa mengubah stok.
  **Penyesuaian** wajib alasan; stok disamakan dengan stok fisik. Bila ada transaksi setelah
  opname, stok baru = stok sekarang + selisih opname (stok fisik dikoreksi transaksi sesudahnya).
- **Impor CSV IPOS** (pemisah `,` atau `;`, kolom Indonesia/Inggris, contoh di `backend/data/`):
  1. `products`: buat/ubah produk berdasarkan SKU.
  2. `sales`: penjualan historis untuk forecasting; **tidak mengubah stok**; impor ulang aman.
  3. `stock`: samakan stok dengan IPOS; tercatat di riwayat dengan alasan impor.
  ```bash
  docker compose exec api python -m app.importer products data/contoh-produk.csv
  ```

## Metode rekomendasi restock (asumsi tim, bisa diubah)

Bantuan keputusan, **bukan** pesanan pembelian otomatis. Kode: `app/services/restock.py`.

1. `rata_rata_harian` = total qty penjualan berhasil dalam `FORECAST_WINDOW_DAYS` (28) hari
   terakhir ÷ jumlah hari berjualan di jendela itu (maks. 28). Jendela dihitung mundur dari
   penjualan terakhir. Untuk toko yang buka tiap hari sama dengan ÷ 28; jeda data (impor IPOS
   berhenti 30 Nov lalu ada transaksi baru) tidak membuat rata-rata ikut turun.
2. `sisa_hari` = stok ÷ rata_rata_harian. Stok ≤ 0 dianggap 0 hari. Produk tanpa penjualan
   tidak punya sisa hari (dianggap aman).
3. Prioritas: **Kritis** bila stok ≤ 0 atau sisa_hari ≤ 3; **Segera restock** bila sisa_hari ≤ 7;
   selain itu **Aman**.
4. `usulan_beli` = max(0, ⌈max(rata_rata × 14, stok_minimum) − stok⌉): cukup untuk 14 hari dan
   tidak kurang dari stok minimum.
5. Flag **Stok perlu diverifikasi** bila stok minus, ada selisih opname yang belum disesuaikan,
   atau produk belum pernah di-opname. Angka rekomendasi produk ber-flag sebaiknya dicek dulu.

Dashboard memakai perhitungan yang sama: *perlu diperiksa* = produk ber-flag,
*perlu restock* = Kritis + Segera restock, *stok aman* = sisanya.

**Transkrip CSV** memakai query yang sama dengan `GET /movements`, jadi isinya identik dengan
riwayat di aplikasi (dites otomatis). Pemisah titik koma dan UTF-8 BOM agar langsung rapi
di Excel berbahasa Indonesia. Waktu dalam WIB.

## Deploy ke Vercel (+ Neon PostgreSQL)

1. **Database (Neon):** buat project di neon.tech, salin connection string **non-pooled**
   (`postgresql://...?sslmode=require`; URL ini diterima apa adanya). Isi tabel dan data demo dari
   komputer sendiri:
   `docker compose run --rm -e DATABASE_URL="<url neon>" api sh -c "alembic upgrade head && python -m app.seed"`
2. **Backend:** proyek Vercel baru dari repo GitHub, Root Directory `backend`
   (entrypoint sudah diatur di `backend/pyproject.toml`). Environment variables: `DATABASE_URL`,
   `JWT_SECRET`. Cek `https://<backend>.vercel.app/api/health`.
3. **Frontend:** ganti `GANTI-DENGAN-URL-BACKEND` di `frontend/vercel.json`, push, lalu proyek Vercel
   baru dengan Root Directory `frontend` (framework Vite terdeteksi otomatis). Panggilan `/api/...`
   diteruskan ke backend, jadi tidak perlu pengaturan CORS.

## Data asli Toko Sunmart Kotabaru (ekspor IPOS)

`backend/data/ipos/*.csv.gz` berisi data asli Juni–November 2026 hasil konversi
`scripts/convert_ipos.py` dari Excel IPOS (versi _Clean): 10.000 produk, 39.364 transaksi
penjualan (127.403 baris), 146.806 riwayat stok, 6 sesi stock opname.

```bash
# komputer sendiri (database Docker)
docker compose exec api python -m app.ipos_load --reset
# database Neon: isi DATABASE_URL di .env dengan URL Neon, lalu
docker compose run --rm api python -m app.ipos_load --reset
```

Pemetaan (asumsi, bisa diubah di skrip konversi):
- Stok aplikasi = stok **toko (UTM)**; hasilnya sama persis dengan kolom STOK di Data_Produk.
  Gudang 2 tidak dihitung; TRANSFER MASUK dari gudang dicatat sebagai barang masuk.
- Qty penjualan dalam satuan dasar (QTY × KONVERSI, mis. 1 DOS = 24 PAC).
- RETUR JUAL, ITEM KELUAR (rusak/expired/dipakai sendiri), dan STOK OPNAME → penyesuaian
  dengan alasan dari kolom keterangan IPOS.
- Kategori = kode JENIS IPOS (211 kode); di halaman kasir tampil sebagai dropdown.
- 7.824 produk belum pernah di-opname di IPOS, sehingga muncul di "Perlu diperiksa".

Akun setelah memuat data asli (kode kasir mengikuti IPOS):

| Username | Password | Peran |
|---|---|---|
| kasir1–kasir5, spv1 | kasir123 | kasir |
| admin, gudang, stok1 | stok123 | pengelola_stok |
| pemilik1 | pemilik123 | pemilik |

## Akun demo

| Username | Password    | Peran           |
|----------|-------------|-----------------|
| kasir1   | kasir123    | kasir           |
| kasir2   | kasir123    | kasir           |
| stok1    | stok123     | pengelola_stok  |
| pemilik1 | pemilik123  | pemilik         |

## Data seed

- 30 produk di 4 kategori, 60 hari penjualan simulasi (random dengan seed tetap),
  barang masuk otomatis saat stok di bawah minimum, opname lengkap H-30 (satu produk
  berselisih lalu disesuaikan dengan alasan) dan opname H-2.
- Kasus uji: **1–2 produk stok minus** (Minyak Goreng 2 L / Susu UHT 1 L),
  **2 produk selisih opname belum disesuaikan** (Gula Pasir -3, Sabun Mandi +2),
  **1 produk belum pernah di-opname** (Kopi Sachet).

## Asumsi (semua bisa diubah lewat `.env`)

| Variabel | Default | Arti |
|---|---|---|
| `ALLOW_NEGATIVE_STOCK` | `true` | Penjualan yang membuat stok minus tetap diproses lalu ditandai (usulan tim) |
| `FORECAST_WINDOW_DAYS` | `28` | N hari untuk rata-rata penjualan harian |
| `PRIORITY_CRITICAL_DAYS` | `3` | Sisa hari ≤ ini → Kritis |
| `PRIORITY_SOON_DAYS` | `7` | Sisa hari ≤ ini → Segera restock |
| `RESTOCK_COVER_DAYS` | `14` | Usulan beli menutup kebutuhan N hari |

Pembagian peran (kasir / pengelola_stok / pemilik read-only) juga asumsi tim.

## Keputusan desain

- `products.current_stock` adalah saldo berjalan; `stock_movements` adalah buku besar.
  Invarian yang dites: stok produk = jumlah semua movement = `stock_after` terakhir.
- `stock_movements` append-only dijaga **trigger database**: UPDATE/DELETE ditolak.
- Constraint di database sebagai lapisan kedua: alasan penyesuaian tidak boleh kosong,
  qty > 0, harga > 0, `difference = physical_qty - system_qty`.
- Waktu disimpan TIMESTAMPTZ dan dikirim API dalam UTC; filter tanggal memakai WIB.
- Pesan error berbahasa Indonesia, format `{"detail": "...", "errors": [...]}`.
