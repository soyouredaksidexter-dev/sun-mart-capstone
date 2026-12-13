import { NavLink, Outlet } from "react-router-dom";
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
    ["/barang-masuk", "Barang masuk", "dl"],
    ["/stok", "Stok terkini", "pkg"],
    ["/opname", "Stock opname", "clip"],
    ["/riwayat", "Riwayat dan transkrip", "hist"],
  ],
  pemilik: [
    ["/dashboard", "Dashboard", "dash"],
    ["/restock", "Rekomendasi restock", "trend"],
    ["/riwayat", "Riwayat dan transkrip", "hist"],
    ["/stok", "Stok terkini", "pkg"],
  ],
};

export function Layout() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <div className="app">
      <aside className="side">
        <div className="logo">
          <span className="sun" />
          Sun Mart
        </div>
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
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
