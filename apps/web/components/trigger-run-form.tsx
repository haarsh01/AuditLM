"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useTriggerRun } from "@/lib/api/hooks";

/** The one suite the service will execute (ADR 0013 §7 — no arbitrary dataset/evaluator
 * combination, ever; mirrors `auditlm_api.suites_registry.SUITE_REGISTRY` exactly). The target
 * URL is the only thing an operator supplies. */
const REGISTERED_SUITE_KEY = "support-bot-http";

export function TriggerRunForm() {
  const [targetUrl, setTargetUrl] = useState("");
  const { mutate, isPending, error } = useTriggerRun();

  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const trimmed = targetUrl.trim();
        if (!trimmed) return;
        mutate({ suiteKey: REGISTERED_SUITE_KEY, targetUrl: trimmed });
        setTargetUrl("");
      }}
    >
      <span className="font-data text-xs text-foreground-subtle">{REGISTERED_SUITE_KEY}</span>
      <Input
        placeholder="Target endpoint URL"
        value={targetUrl}
        onChange={(e) => setTargetUrl(e.target.value)}
        aria-label="Target endpoint URL"
        className="w-64"
        required
      />
      <Button type="submit" size="sm" disabled={isPending || !targetUrl.trim()}>
        {isPending ? "Starting…" : "New run"}
      </Button>
      {error ? (
        <span className="text-xs text-block">{(error as Error).message}</span>
      ) : null}
    </form>
  );
}
