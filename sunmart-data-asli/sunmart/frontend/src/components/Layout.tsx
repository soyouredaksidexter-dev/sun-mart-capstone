import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { ROLE_LABEL } from "../lib/format";
import type { Role } from "../lib/types";
import { Icon, type IconName } from "./ui";

/** Menu per peran, sama dengan prototipe. Akses sebenarnya tetap dijaga backend (403). */
export const NAV: Record<Role, [path: string, label: string, icon: IconName][]> = {
  kasir: [
    ["/kasir", "Kasir", "cart"],
    ["/stok", "Stok terkini", "pkg"],
  ],
  pengelola_stok: [
    ["/dashboard", "Dashboard", "dash"],
    ["/produk", "Data produk", "pkg"],
    ["/kategori", "Kategori", "tag"],
    ["/barang-masuk", "Barang masuk", "dl"],
    ["/barang-keluar", "Barang keluar", "ul"],
    ["/stok", "Stok terkini", "pkg"],
    ["/opname", "Stock opname", "clip"],
    ["/riwayat", "Riwayat dan transkrip", "hist"],
  ],
  // Pemilik: semua menu kasir + pengelola stok + rekomendasi restock; analisis penjualan ada di Dashboard (revisi tim).
  pemilik: [
    ["/dashboard", "Dashboard", "dash"],
    ["/restock", "Rekomendasi restock", "trend"],
    ["/kasir", "Kasir", "cart"],
    ["/produk", "Data produk", "pkg"],
    ["/kategori", "Kategori", "tag"],
    ["/barang-masuk", "Barang masuk", "dl"],
    ["/barang-keluar", "Barang keluar", "ul"],
    ["/stok", "Stok terkini", "pkg"],
    ["/opname", "Stock opname", "clip"],
    ["/riwayat", "Riwayat dan transkrip", "hist"],
  ],
};

function MenuIcon({ open }: { open: boolean }) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true">
      {open ? <path d="M6 6l12 12M18 6 6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
    </svg>
  );
}

export function Layout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]); // tutup menu mobile setelah pindah halaman
  if (!user) return null;

  return (
    <div className="app">
      <aside className={`side${open ? " open" : ""}`}>
        <div className="side-top">
          <div className="logo">
            <img src="/logo-sunmart.png" alt="SunMart" />
          </div>
          <button className="menu-btn" aria-label={open ? "Tutup menu" : "Buka menu"} aria-expanded={open}
            onClick={() => setOpen(!open)}>
            <MenuIcon open={open} />
          </button>
        </div>
        <nav className="side-body">
          {NAV[user.role].map(([path, label, icon]) => (
            <NavLink key={path} to={path} className={({ isActive }) => `nav${isActive ? " on" : ""}`}>
              <Icon name={icon} />
              {label}
            </NavLink>
          ))}
          <div className="me">
            <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <Icon name="user" />
              <span>
                <b>{ROLE_LABEL[user.role]}</b>
                {user.name.toLowerCase() !== ROLE_LABEL[user.role].toLowerCase() && (
                  <>
                    <br />
                    <span style={{ color: "#BBF7D0" }}>{user.name}</span>
                  </>
                )}
              </span>
            </span>
            <button className="btn" style={{ minHeight: 40, color: "#14532D", background: "#fff" }} onClick={logout}>
              Keluar
            </button>
          </div>
        </nav>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
