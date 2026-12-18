import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { setUnauthorizedHandler, tokenStore } from "@/services/api";
import { authApi } from "@/services";
import type { User } from "@/types";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (u: string, p: string) => Promise<void>;
  logout: () => void;
  has: (perm: string) => boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(!!tokenStore.get());
  const qc = useQueryClient();

  const logout = useCallback(() => {
    authApi.logout();
    setUser(null);
    qc.clear();
  }, [qc]);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    if (!tokenStore.get()) return;
    authApi.me().then(setUser).catch(() => tokenStore.clear()).finally(() => setLoading(false));
  }, [logout]);

  const login = useCallback(async (u: string, p: string) => {
    const r = await authApi.login(u, p);
    setUser(r.user);
  }, []);

  const value = useMemo<AuthCtx>(() => ({
    user, loading, login, logout,
    has: (perm: string) => !!user?.permissions.includes(perm),
  }), [user, loading, login, logout]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth must be used inside AuthProvider");
  return c;
}

export const PERM = {
  CREATE: "report.create", EXECUTE: "report.execute", EXPORT: "report.export", SCHEDULE: "report.schedule",
  SHARE: "report.share", SENSITIVE: "field.sensitive", AI: "ai.use", ADMIN: "admin",
} as const;
