export class ApiNotFoundError extends Error {
  constructor(resource: string) {
    super(`${resource} not found`);
    this.name = "ApiNotFoundError";
  }
}

/** ADR 0014 — thrown by both `http-client.ts` (a real 401/403) and `fixture-client.ts` (an
 * unknown/revoked fixture key) so `useAuth()` can treat "not authenticated" identically either
 * way. */
export class ApiAuthError extends Error {
  constructor(message = "invalid, missing, or revoked API key") {
    super(message);
    this.name = "ApiAuthError";
  }
}
