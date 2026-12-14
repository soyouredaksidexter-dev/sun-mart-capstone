"""Ubah ekspor Excel IPOS (versi _Clean) menjadi CSV siap-muat untuk app.ipos_load.

Pemakaian (alat pengembang, perlu pandas + openpyxl):
  python scripts/convert_ipos.py "<folder excel>" data/ipos

Input  : Data_Produk_Clean.xlsx, Transaksi_Penjualan_Clean.xlsx, Mutasi_Stok_Clean.xlsx
Output : data/ipos/<tabel>.csv.gz

Keputusan pemetaan (asumsi, lihat README):
- Stok aplikasi = stok toko (DEPT UTM); sama persis dengan kolom STOK di Data_Produk.
  Gudang 2 (GD2) tidak dihitung; TRANSFER MASUK dari gudang dicatat sebagai barang masuk.
- Qty penjualan dalam satuan dasar = QTY x KONVERSI.
- RETUR JUAL, ITEM KELUAR (rusak/expired/dipakai), STOK OPNAME -> penyesuaian beralasan.
- Waktu WIB: saldo awal 06.00, barang masuk 08.00/08.30, penjualan & retur = jam transaksi,
  item keluar 13.00, opname 22.00. Riwayat dihitung urut waktu per produk.
"""

from __future__ import annotations

import csv
import gzip
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.ipos_load import IPOS_USER_ID  # noqa: E402

TZ = "+07:00"


def ts(d: datetime, t: time, sec: int = 0) -> datetime:
    return datetime.combine(d.date(), t) + timedelta(seconds=sec)


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%d %H:%M:%S") + TZ


def money(x: float) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(order=True)
class Ev:
    at: datetime
    seq: int
    pid: int = field(compare=False)
    kind: str = field(compare=False)  # INITIAL | GOODS_IN | SALE | ADJ | OPNAME
    qty: int = field(compare=False)
    user: int = field(compare=False)
    ref: tuple = field(compare=False, default=())


def main(src: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rd = lambda f: pd.read_excel(src / f, dtype={"KODEITEM": str}, engine="openpyxl")  # noqa: E731
    p, j, m = rd("Data_Produk_Clean.xlsx"), rd("Transaksi_Penjualan_Clean.xlsx"), rd("Mutasi_Stok_Clean.xlsx")
    m = m[m.DEPT == "UTM"].reset_index(drop=True)
    uid = lambda code: IPOS_USER_ID[str(code).strip().upper()]  # noqa: E731

    pid = {k: i + 1 for i, k in enumerate(p.KODEITEM)}
    evs: list[Ev] = []
    seq = 0

    def add(**kw: object) -> None:
        nonlocal seq
        seq += 1
        evs.append(Ev(seq=seq, **kw))  # type: ignore[arg-type]

    # Saldo awal
    for r in m[m.TIPETRANSAKSI == "SALDO AWAL"].itertuples():
        if r.QTYMASUK - r.QTYKELUAR:
            add(at=ts(r.TANGGAL, time(6)), pid=pid[r.KODEITEM], kind="INITIAL",
                qty=int(r.QTYMASUK - r.QTYKELUAR), user=uid(r.USER), ref=("Saldo awal IPOS",))

    # Barang masuk: pembelian & transfer dari gudang (satu penerimaan per nomor transaksi)
    receipts: list[tuple[int, int, datetime]] = []
    receipt_items: list[tuple] = []
    for tipe, jam in (("PEMBELIAN", time(8)), ("TRANSFER MASUK", time(8, 30))):
        rows = m[m.TIPETRANSAKSI == tipe]
        for k, (no, grp) in enumerate(rows.groupby("NOTRANSAKSI", sort=True)):
            first = grp.iloc[0]
            at = ts(first.TANGGAL, jam, k % 1800)
            rid = len(receipts) + 1
            receipts.append((rid, uid(first.USER), at))
            for r in grp.itertuples():
                note = (f"Pembelian dari supplier {r.REFERENSI} ({no})" if tipe == "PEMBELIAN"
                        else f"Transfer dari Gudang 2 ({no})")
                receipt_items.append((len(receipt_items) + 1, rid, pid[r.KODEITEM], int(r.QTYMASUK), note))
                add(at=at, pid=pid[r.KODEITEM], kind="GOODS_IN", qty=int(r.QTYMASUK),
                    user=uid(r.USER), ref=("goods_receipt", rid, note))

    # Penjualan (kasir & penjualan biasa)
    sales: list[tuple] = []
    sale_items: list[tuple] = []
    jual = j[j.TIPETRANSAKSI != "RETUR JUAL"]
    for no, grp in jual.groupby("NOTRANSAKSI", sort=True):
        first = grp.iloc[0]
        at = datetime.combine(first.TANGGAL.date(), datetime.strptime(first.JAM, "%H:%M:%S").time())
        sid = len(sales) + 1
        total = Decimal(0)
        for r in grp.itertuples():
            q = int(r.QTY * r.KONVERSI)
            price = money(r.SUBTOTAL / q)
            total += price * q
            sale_items.append((len(sale_items) + 1, sid, pid[r.KODEITEM], q, price))
            add(at=at, pid=pid[r.KODEITEM], kind="SALE", qty=-q, user=uid(r.USERKASIR), ref=("sale", sid))
        sales.append((sid, f"ipos:{no}", uid(first.USERKASIR), total, "SUCCESS", at))

    # Retur jual: jam & alasan dari laporan penjualan
    retur_info = {(r.NOTRANSAKSI, r.KODEITEM): (r.JAM, r.KETERANGAN)
                  for r in j[j.TIPETRANSAKSI == "RETUR JUAL"].itertuples()}
    for r in m[m.TIPETRANSAKSI == "RETUR JUAL"].itertuples():
        jam, ket = retur_info.get((r.NOTRANSAKSI, r.KODEITEM), ("12:00:00", "Retur penjualan"))
        at = datetime.combine(r.TANGGAL.date(), datetime.strptime(jam, "%H:%M:%S").time())
        add(at=at, pid=pid[r.KODEITEM], kind="ADJ", qty=int(r.QTYMASUK - r.QTYKELUAR), user=uid(r.USER),
            ref=(f"Retur penjualan {r.NOTRANSAKSI}: {ket}",))

    # Item keluar: rusak, expired, dipakai sendiri
    for k, r in enumerate(m[m.TIPETRANSAKSI == "ITEM KELUAR"].itertuples()):
        add(at=ts(r.TANGGAL, time(13), k % 1800), pid=pid[r.KODEITEM], kind="ADJ",
            qty=int(r.QTYMASUK - r.QTYKELUAR), user=uid(r.USER), ref=(f"{r.KETERANGAN} ({r.NOTRANSAKSI})",))

    # Stok opname: satu sesi per tanggal
    for r in m[m.TIPETRANSAKSI == "STOK OPNAME"].itertuples():
        add(at=ts(r.TANGGAL, time(22)), pid=pid[r.KODEITEM], kind="OPNAME",
            qty=int(r.QTYMASUK - r.QTYKELUAR), user=uid(r.USER), ref=(r.KETERANGAN,))

    # Riwayat urut waktu; stock_after dihitung berjalan per produk
    evs.sort()
    stock: dict[int, int] = defaultdict(int)
    last_opname: dict[int, datetime] = {}
    movements, adjustments, opnames, opname_items = [], [], {}, []
    for e in evs:
        before = stock[e.pid]
        stock[e.pid] = before + e.qty
        after = stock[e.pid]
        mid = len(movements) + 1
        if e.kind == "INITIAL":
            movements.append((mid, e.pid, "INITIAL", e.qty, after, "import", "", e.ref[0], e.user, iso(e.at)))
        elif e.kind == "GOODS_IN":
            movements.append((mid, e.pid, "GOODS_IN", e.qty, after, "goods_receipt", e.ref[1], e.ref[2], e.user, iso(e.at)))
        elif e.kind == "SALE":
            movements.append((mid, e.pid, "SALE", e.qty, after, "sale", e.ref[1], "", e.user, iso(e.at)))
        else:
            item_id = ""
            reason = e.ref[0]
            if e.kind == "OPNAME":
                key = e.at.date()
                if key not in opnames:
                    opnames[key] = (len(opnames) + 1, e.user, iso(e.at))
                if before + e.qty < 0:
                    raise SystemExit(f"Opname menghasilkan stok fisik negatif untuk produk {e.pid}")
                item_id = len(opname_items) + 1
                opname_items.append((item_id, opnames[key][0], e.pid, before, before + e.qty, e.qty))
                reason = f"Stok opname: {reason}"
                last_opname[e.pid] = e.at
            aid = len(adjustments) + 1
            adjustments.append((aid, e.pid, item_id, e.qty, reason, e.user, iso(e.at)))
            movements.append((mid, e.pid, "ADJUSTMENT", e.qty, after, "stock_adjustment", aid, reason, e.user, iso(e.at)))

    # Produk: stok akhir harus sama dengan kolom STOK IPOS
    products = []
    mismatch = 0
    for r in p.itertuples():
        i = pid[r.KODEITEM]
        mismatch += stock[i] != int(r.STOK)
        products.append((i, r.KODEITEM, r.NAMAITEM.strip(), str(r.JENIS).strip(), money(r.HARGAJUAL1),
                         int(r.STOKMIN), stock[i], iso(last_opname[i]) if i in last_opname else "", "", "t"))
    if mismatch:
        raise SystemExit(f"{mismatch} produk: stok hasil riwayat tidak sama dengan kolom STOK IPOS")

    def write(name: str, header: list[str], rows: list[tuple]) -> None:
        with gzip.open(out / f"{name}.csv.gz", "wt", newline="", encoding="utf-8", compresslevel=9) as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        print(f"{name}: {len(rows)} baris")

    from app.ipos_load import TABLES
    cols = dict(TABLES)
    write("products", cols["products"], products)
    write("sales", cols["sales"], [(a, b, c, d, e, iso(f)) for a, b, c, d, e, f in sales])
    write("sale_items", cols["sale_items"], sale_items)
    write("goods_receipts", cols["goods_receipts"], [(a, b, iso(c)) for a, b, c in receipts])
    write("goods_receipt_items", cols["goods_receipt_items"], receipt_items)
    write("stock_opnames", cols["stock_opnames"], sorted(opnames.values()))
    write("stock_opname_items", cols["stock_opname_items"], opname_items)
    write("stock_adjustments", cols["stock_adjustments"], adjustments)
    write("stock_movements", cols["stock_movements"], movements)
    neg = sum(v < 0 for v in stock.values())
    print(f"Stok akhir cocok dengan IPOS untuk {len(products)} produk; stok minus: {neg}; "
          f"produk pernah opname: {len(last_opname)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
