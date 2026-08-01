/**
 * Frontend mirror of the backend's role ordering (ADR 0014, `apps/api/src/auditlm_api/auth.py`):
 * each role is a strict superset of the one before it (viewer < operator < admin), so gating is a
 * single rank comparison — no separate per-action permission matrix to keep in sync.
 */
import type { Role } from "@/lib/api/types";

const ROLE_RANK: Record<Role, number> = { viewer: 0, operator: 1, admin: 2 };

export function roleAtLeast(role: Role | undefined, minRole: Role): boolean {
  if (!role) return false;
  return ROLE_RANK[role] >= ROLE_RANK[minRole];
}
