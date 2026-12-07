import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { UNAUTHORIZED_EVENT } from "./api";

/**
 * Dashboard session state.
 *
 * The server owns the session: an HttpOnly cookie plus a row in its `sessions`
 * table. The client never sees a token, so this context only tracks whether the
 * cookie is currently accepted. `status` is "loading" until the first
 * /api/auth/me answers, which keeps the UI from flashing the login screen at an
 * operator who is already signed in.
 */
export type AuthStatus = "loading" | "authenticated" | "anonymous";

type AuthState = {
  status: AuthStatus;
  user: string | null;
  /** True when the server has a password configured at all. */
  configured: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  /** Called by the API client when any request comes back 401. */
  expire: () => void;
};

const AuthCtx = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthCtx);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

type Me = {
  authenticated: boolean;
  user: string | null;
  expires_at: string | null;
  configured: boolean;
};

async function fetchMe(): Promise<Me> {
  const res = await fetch("/api/auth/me", { credentials: "same-origin" });
  if (!res.ok) throw new Error(`auth check failed (${res.status})`);
  return (await res.json()) as Me;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<string | null>(null);
  const [configured, setConfigured] = useState(true);

  useEffect(() => {
    let cancelled = false;
    fetchMe()
      .then((me) => {
        if (cancelled) return;
        setUser(me.user);
        setConfigured(me.configured);
        setStatus(me.authenticated ? "authenticated" : "anonymous");
      })
      .catch(() => {
        // The API being unreachable is not the same as being signed out; show
        // the login screen so the operator gets a usable error instead of a
        // blank dashboard.
        if (!cancelled) setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ username, password }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(
        typeof body?.detail === "string" ? body.detail : "Sign in failed.",
      );
    }
    setUser(body.user ?? username);
    setConfigured(true);
    setStatus("authenticated");
  }, []);

  const logout = useCallback(async () => {
    try {
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
      });
    } finally {
      setUser(null);
      setStatus("anonymous");
    }
  }, []);

  const expire = useCallback(() => {
    setUser(null);
    setStatus("anonymous");
  }, []);

  // Any 401 from the API client drops the operator back to the login screen.
  useEffect(() => {
    const onUnauthorized = () => setStatus("anonymous");
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const value = useMemo(
    () => ({ status, user, configured, login, logout, expire }),
    [status, user, configured, login, logout, expire],
  );

  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}
