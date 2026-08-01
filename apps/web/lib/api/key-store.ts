/**
 * Client-side storage for the operator's own API key (ADR 0014). Replaces the Phase 6B/6C
 * build-time `NEXT_PUBLIC_API_TOKEN` — the key is entered once via `KeyEntry`, kept in
 * `localStorage`, and sent as the bearer token on every request `http-client.ts` makes (reads now
 * require auth too, not just the one write endpoint 6B had). Never sent anywhere but the
 * configured `NEXT_PUBLIC_API_BASE_URL`; never logged.
 */
const STORAGE_KEY = "auditlm.apiKey";

// A same-tab pub/sub — the browser's own `storage` event only fires in *other* tabs, so
// `auth-context.tsx`'s `useSyncExternalStore` needs this to notice a same-tab sign-in/out.
type Listener = () => void;
const listeners = new Set<Listener>();

function notify(): void {
  listeners.forEach((listener) => listener());
}

export function subscribeApiKey(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * `null` means "never touched this browser" — `fixture-client.ts` treats that (and only that) as
 * the offline demo default (admin, so every pre-6D screen/test still shows everything with zero
 * auth setup). An explicit sign-out stores `""` rather than removing the item, so it reads as
 * "signed out" rather than being indistinguishable from "never signed in."
 */
export function getStoredApiKey(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(STORAGE_KEY);
}

export function setStoredApiKey(key: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, key);
  notify();
}

export function clearStoredApiKey(): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, "");
  notify();
}
