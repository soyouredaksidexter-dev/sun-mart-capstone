import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout, NAV } from "./components/Layout";
import { useAuth } from "./lib/auth";
import type { Role } from "./lib/types";
import { BarangKeluar } from "./pages/BarangKeluar";
import { BarangMasuk } from "./pages/BarangMasuk";
import { Kategori } from "./pages/Kategori";
import { Dashboard } from "./pages/Dashboard";
import { Kasir } from "./pages/Kasir";
import { Login } from "./pages/Login";
import { Opname } from "./pages/Opname";
import { Produk } from "./pages/Produk";
import { Restock } from "./pages/Restock";
import { Riwayat } from "./pages/Riwayat";
import { Stok } from "./pages/Stok";

const PAGES: [path: string, el: ReactNode][] = [
  ["/kasir", <Kasir />],
  ["/stok", <Stok />],
  ["/dashboard", <Dashboard />],
  ["/produk", <Produk />],
  ["/barang-masuk", <BarangMasuk />],
  ["/barang-keluar", <BarangKeluar />],
  ["/kategori", <Kategori />],
  ["/opname", <Opname />],
  ["/riwayat", <Riwayat />],
  ["/restock", <Restock />],
];

const allowed = (role: Role, path: string) => NAV[role].some(([p]) => p === path);

export function App() {
  const { user, loading } = useAuth();
  if (loading) return <div className="main"><div className="sub">Memuat sesi...</div></div>;
  if (!user) return <Login />;
  const home = NAV[user.role][0][0];
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          {PAGES.map(([path, el]) => (
            <Route key={path} path={path} element={allowed(user.role, path) ? el : <Navigate to={home} replace />} />
          ))}
          <Route path="*" element={<Navigate to={home} replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
