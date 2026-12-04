import { FormEvent, useState } from "react";
import { Activity, ArrowRight, Eye, EyeOff, LockKeyhole } from "lucide-react";
import { useAuth } from "./AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    const submittedPassword = password;
    setPassword("");
    try {
      await login(username.trim(), submittedPassword);
    } catch (reason) {
      if (reason instanceof Error && reason.name !== "AbortError") setError(reason.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-page">
      <header className="login-header">
        <div className="login-brand"><span className="login-brand-icon"><Activity size={21} aria-hidden="true" /></span>NetPulse</div>
        <span className="login-header-label">NETWORK OPERATIONS</span>
      </header>
      <div className="login-layout">
        <section className="login-panel" aria-labelledby="login-title">
          <div className="login-kicker"><span /> SECURE ACCESS</div>
          <h1 id="login-title">Sign in to NetPulse</h1>
          <p className="login-subtitle">Your network, in view.</p>
          <form className="login-form" onSubmit={submit}>
            <label htmlFor="username">Username</label>
            <input id="username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required disabled={loading} />
            <label htmlFor="password">Password</label>
            <div className="password-field">
              <input id="password" type={showPassword ? "text" : "password"} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required disabled={loading} />
              <button type="button" className="password-toggle" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? "Hide password" : "Show password"} title={showPassword ? "Hide password" : "Show password"} disabled={loading}>
                {showPassword ? <EyeOff size={19} aria-hidden="true" /> : <Eye size={19} aria-hidden="true" />}
              </button>
            </div>
            {error && <p className="login-error" role="alert">{error}</p>}
            <button type="submit" className="login-submit" disabled={loading}>
              <span>{loading ? "Signing in..." : "Sign in"}</span><ArrowRight size={18} aria-hidden="true" />
            </button>
          </form>
          <div className="login-security"><LockKeyhole size={15} aria-hidden="true" /> Authorized access only</div>
        </section>
      </div>
      <footer className="login-footer"><span>NETPULSE</span><span>NETWORK MANAGEMENT</span></footer>
    </main>
  );
}