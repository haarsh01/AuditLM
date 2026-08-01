"use client";

/**
 * Phase 6D (ADR 0014) role context. Wraps `GET /me` (`useMe`) around whatever key is currently in
 * `key-store.ts`, so every screen can gate an action by role via one hook instead of re-deriving
 * auth state per component. Unauthenticated (`me` undefined) is the safe default — nothing
 * privileged renders until a key resolves to a principal.
 */
import { createContext, useContext, useSyncExternalStore } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  clearStoredApiKey,
  getStoredApiKey,
  setStoredApiKey,
  subscribeApiKey,
} from "@/lib/api/key-store";
import { useMe } from "@/lib/api/hooks";
import { roleAtLeast } from "@/lib/api/rbac";
import type { PrincipalView, Role } from "@/lib/api/types";

function getServerSnapshot(): null {
  return null;
}

interface AuthContextValue {
  apiKey: string | null;
  me: PrincipalView | undefined;
  isLoading: boolean;
  isError: boolean;
  signIn: (key: string) => void;
  signOut: () => void;
  hasRole: (minRole: Role) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // The stored key is external mutable state (localStorage, shared with key-store.ts's same-tab
  // pub/sub) — `useSyncExternalStore` is the correct primitive for it, rather than an effect that
  // copies it into local state (which trips react-hooks' "no setState in an effect body" rule and
  // costs an extra render besides). `getServerSnapshot` returns null so SSR markup never assumes
  // a signed-in principal.
  const apiKey = useSyncExternalStore(subscribeApiKey, getStoredApiKey, getServerSnapshot);
  const queryClient = useQueryClient();

  const { data: me, isLoading, isError } = useMe(apiKey);

  function signIn(key: string): void {
    setStoredApiKey(key);
    void queryClient.invalidateQueries();
  }

  function signOut(): void {
    clearStoredApiKey();
    void queryClient.invalidateQueries();
  }

  function hasRole(minRole: Role): boolean {
    return roleAtLeast(me?.role, minRole);
  }

  return (
    <AuthContext.Provider value={{ apiKey, me, isLoading, isError, signIn, signOut, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
