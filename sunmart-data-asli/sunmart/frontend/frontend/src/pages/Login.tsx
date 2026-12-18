import { useState, type FormEvent } from "react";
import { Icon } from "../components/ui";
import { useAuth } from "../lib/auth";

export function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);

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
        <h2 style={{ fontSize: 28, textAlign: "center" }}>Masuk</h2>
        <div className="sub" style={{ textAlign: "center", marginTop: -6 }}>Masukkan username dan password akun Anda.</div>
        <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div>
            <label htmlFor="u">Username</label>
            <input id="u" className="in" autoComplete="username" value={username}
              onChange={(e) => setUsername(e.target.value)} required />
          </div>
          <div>
            <label htmlFor="p">Password</label>
            <div style={{ position: "relative" }}>
              <input id="p" className="in" type={show ? "text" : "password"} autoComplete="current-password"
                value={password} onChange={(e) => setPassword(e.target.value)} required style={{ paddingRight: 52 }} />
              <button type="button" onClick={() => setShow((v) => !v)}
                aria-label={show ? "Sembunyikan password" : "Lihat password"} title={show ? "Sembunyikan password" : "Lihat password"}
                style={{ position: "absolute", right: 6, top: "50%", transform: "translateY(-50%)", width: 40, height: 40,
                  border: 0, borderRadius: 10, background: "transparent", color: "var(--mu)", cursor: "pointer",
                  display: "grid", placeItems: "center" }}>
                <Icon name={show ? "eyeOff" : "eye"} size={20} />
              </button>
            </div>
          </div>
          {error && <div className="err-box" role="alert">{error}</div>}
          <button className="btn p" type="submit" disabled={busy}>
            {busy ? "Memeriksa..." : "Masuk"}
          </button>
        </form>
      </div>
    </div>
  );
}
