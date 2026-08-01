"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/lib/auth-context";

/** ADR 0014 — the one place an operator pastes their API key. Stored client-side (`key-store.ts`)
 * and sent as the bearer token on every request from then on; nothing is collected server-side by
 * this component itself. */
export function KeyEntry() {
  const { apiKey, me, isLoading, isError, signIn, signOut } = useAuth();
  const [value, setValue] = useState("");
  const hasInvalidStoredKey = Boolean(apiKey) && !isLoading && isError;

  if (me) {
    return (
      <div className="flex items-center gap-2">
        <Badge variant="accent">{me.role}</Badge>
        <span className="text-xs text-foreground-muted">{me.name}</span>
        <Button type="button" size="sm" variant="ghost" onClick={signOut}>
          Sign out
        </Button>
      </div>
    );
  }

  return (
    <form
      className="flex items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const trimmed = value.trim();
        if (!trimmed) return;
        signIn(trimmed);
        setValue("");
      }}
    >
      <Input
        type="password"
        placeholder="API key"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        aria-label="API key"
        className="w-40"
      />
      <Button type="submit" size="sm" disabled={!value.trim()}>
        Sign in
      </Button>
      {hasInvalidStoredKey ? (
        <span className="text-xs text-block">Invalid or revoked key</span>
      ) : null}
    </form>
  );
}
