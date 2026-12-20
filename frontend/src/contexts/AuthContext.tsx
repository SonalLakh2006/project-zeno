import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest, clearTokens, getAccessToken, getRefreshToken, setTokens } from "../api/client";

export interface ZenoUser {
  id: string;
  email: string;
  full_name: string;
  role: "student" | "teacher" | "admin" | "parent";
  institution_id: string | null;
  country: string;
  preferred_language: string;
  age: number | null;
  is_minor: boolean;
  onboarding_completed: boolean;
  profile?: Record<string, any>;
}

interface AuthCtx {
  user: ZenoUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<ZenoUser>;
  register: (payload: Record<string, any>) => Promise<ZenoUser>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthCtx>({} as AuthCtx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<ZenoUser | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    if (!getAccessToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiRequest<ZenoUser>("/auth/me");
      setUser(me);
    } catch {
      clearTokens();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const res = await apiRequest("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    return res.user;
  };

  const register = async (payload: Record<string, any>) => {
    const res = await apiRequest("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    return res.user;
  };

  const logout = async () => {
    const rt = getRefreshToken();
    if (rt) {
      try {
        await apiRequest("/auth/logout", { method: "POST", body: JSON.stringify({ refresh_token: rt }) });
      } catch {
        /* ignore */
      }
    }
    clearTokens();
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
