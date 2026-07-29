/**
 * The Phase 6A/6B seam (ADR 0011). Every screen calls only `api`'s typed functions — never fetch
 * or a fixture import directly. This file is the single dispatch point: `fixture-client.ts` (the
 * default, fully offline) or `http-client.ts` (the live FastAPI service, ADR 0012), selected by
 * `NEXT_PUBLIC_API_BASE_URL`. No component, hook, or type anywhere else needs to know which one is
 * active.
 */
import type { ApiClient } from "@/lib/api/contract";
import { fixtureApi } from "@/lib/api/fixture-client";
import { httpApi } from "@/lib/api/http-client";

export { ApiNotFoundError } from "@/lib/api/errors";

export const api: ApiClient = process.env.NEXT_PUBLIC_API_BASE_URL ? httpApi : fixtureApi;
