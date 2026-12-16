import { useState, type FormEvent } from "react";
import { Bubble, type IconName } from "../components/ui";
import { useAuth } from "../lib/auth";

/** Akun demo dari seed. Kartu peran hanya mengisi form; login tetap lewat username/password. */
const DEMO: [username: string, password: string, icon: IconName, title: string, desc: string][] = [
  ["kasir1", "kasir123", "cart", "Kasir", "Proses penjualan dan lihat stok terkini"],
  ["stok1", "stok123", "clip", "Pengelola stok", "Kelola produk, barang masuk, opname, dan penyesuaian"],
  ["pemilik1", "pemilik123", "trend", "Pemilik", "Pantau dashboard dan rekomendasi restock (hanya melihat)"],
];

export function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal masuk.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="lp">
        <div className="logo logo-lg" style={{ padding: 0 }}>
          <img src="/logo-sunmart.png" alt="SunMart" />
        </div>
        <h1 style={{ fontSize: 38, lineHeight: "46px", maxWidth: 420 }}>Stok akurat, restock tepat.</h1>
        <p style={{ maxWidth: 420, color: "#DCFCE7", fontSize: 16, lineHeight: "24px", margin: 0 }}>
          Catat penjualan dan barang masuk, cocokkan stok fisik dengan opname, lalu lihat produk mana yang perlu
          dibeli lebih dulu.
        </p>
      </div>
      <div className="rp">
        <h2 style={{ fontSize: 24 }}>Masuk</h2>
        <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div>
            <label htmlFor="u">Username</label>
            <input id="u" className="in" autoComplete="username" value={username}
              onChange={(e) => setUsername(e.target.value)} required />
          </div>
          <div>
            <label htmlFor="p">Password</label>
            <input id="p" className="in" type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} required />
          </div>
          {error && <div className="err-box" role="alert">{error}</div>}
          <button className="btn p" type="submit" disabled={busy}>
            {busy ? "Memeriksa..." : "Masuk"}
          </button>
        </form>
        <div className="sub" style={{ margin: "10px 0 0" }}>
          Akun demo (prototipe, data contoh). Klik untuk mengisi form:
        </div>
        {DEMO.map(([u, pw, icon, title, desc]) => (
          <button key={u} type="button" className={`role${username === u ? " on" : ""}`}
            onClick={() => { setUsername(u); setPassword(pw); setError(null); }}>
            <Bubble name={icon} bg="#DCFCE7" fg="#166534" />
            <span>
              <b style={{ fontSize: 16 }}>{title}</b> <span className="mono" style={{ color: "var(--mu)", fontSize: 12 }}>{u}</span>
              <br />
              <span style={{ color: "var(--mu)" }}>{desc}</span>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
