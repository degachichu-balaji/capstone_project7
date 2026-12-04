import { createContext, ReactNode, useContext, useEffect, useRef, useState } from "react";
import { ApiClient } from "./api";
import { TokenResponse, UserProfile } from "./auth-types";

type Session = { user: UserProfile; api: ApiClient };
type AuthContextValue = {
  session: Session | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function isToken(value: unknown): value is TokenResponse {
  if (typeof value !== "object" || value === null) return false;
  const token = value as Record<string, unknown>;
  return typeof token.access_token === "string" && token.access_token.length > 0 && token.token_type === "bearer";
}

function isProfile(value: unknown): value is UserProfile {
  if (typeof value !== "object" || value === null) return false;
  const user = value as Record<string, unknown>;
  return typeof user.id === "number" && typeof user.username === "string" &&
    (user.role === "admin" || user.role === "viewer") && user.is_active === true &&
    typeof user.created_at === "string";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const active = useRef<AbortController | null>(null);

  function logout() {
    active.current?.abort();
    active.current = null;
    setSession(null);
  }

  async function login(username: string, password: string) {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const guest = new ApiClient(null, controller.signal);
    try {
      const token = await guest.request("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!isToken(token)) throw new Error("Unable to sign in. Please try again.");
      const api = new ApiClient(token.access_token, controller.signal, () => {
        if (active.current === controller) logout();
      });
      const user = await api.request("/auth/me");
      if (!isProfile(user)) throw new Error("Unable to sign in. Please try again.");
      if (active.current === controller && !controller.signal.aborted) setSession({ user, api });
    } catch (error) {
      if (active.current === controller) active.current = null;
      controller.abort();
      throw error;
    }
  }

  useEffect(() => () => active.current?.abort(), []);

  return <AuthContext.Provider value={{ session, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("AuthProvider is required.");
  return context;
}