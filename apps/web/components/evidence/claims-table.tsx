import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** `EvaluationResult.metadata.claims` from `rag_claims` — real structured content the evaluator
 * emits (auditlm_evaluators.rag.claim_attribution), not part of the frozen wire schema (which
 * types `metadata` as an open dict). Read defensively; absent fields simply don't render. */
export interface RagClaim {
  claim_text: string;
  support: string;
  verdict: string;
  supporting_span_ids: string[];
  cited_ids: string[];
  citation_correct: boolean;
  correct_vs_gold: boolean;
}

const VERDICT_VARIANT: Record<string, "pass" | "warn" | "block"> = {
  supported_cited: "pass",
  supported_uncited: "warn",
  unsupported_cited: "block",
  unsupported_uncited: "block",
};

export function ClaimsTable({ claims }: { claims: RagClaim[] }) {
  if (claims.length === 0) {
    return <p className="text-sm text-foreground-muted">No claims were decomposed for this case.</p>;
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Claim</TableHead>
          <TableHead>Verdict</TableHead>
          <TableHead>Cited</TableHead>
          <TableHead>Supported by</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {claims.map((claim, i) => (
          <TableRow key={i}>
            <TableCell className="max-w-sm text-sm text-foreground">{claim.claim_text}</TableCell>
            <TableCell>
              <Badge variant={VERDICT_VARIANT[claim.verdict] ?? "neutral"}>
                {claim.verdict.replaceAll("_", " ")}
              </Badge>
              {!claim.citation_correct ? (
                <Badge variant="block" className="ml-1.5">
                  fabricated citation
                </Badge>
              ) : null}
            </TableCell>
            <TableCell className="font-data text-xs">
              {claim.cited_ids.length > 0 ? claim.cited_ids.join(", ") : "—"}
            </TableCell>
            <TableCell className="font-data text-xs">
              {claim.supporting_span_ids.length > 0 ? claim.supporting_span_ids.join(", ") : "—"}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
