/** The report data from cli/securityvalley/memory/report.py (schema securityvalley.report/2). */

export type Status = "open" | "regressed" | "fixed" | "accepted_risk" | "false_positive";
export type Severity = "critical" | "high" | "medium" | "low" | "info";

export type HistoryEvent = { at: string; status: Status; by: string; run: string; note: string };

export type Proof = {
  method: string; path: string; url: string | null; curl: string; body: string | null;
  expect_status: number | null; expect_contains: string | null; needs_auth: boolean;
  steps: string[]; fixed_when: string;
};

export type Finding = {
  ref: string; id: string; title: string; severity: Severity; status: Status;
  category: string; cwe: string; owasp: string; endpoint: string;
  cvss: { range: string; vector: string | null; score: number | null; rating: string | null };
  fix_window: string | null; first_recorded: string; last_changed: string; last_checked_by: string;
  last_evidence: string; retest_outcome: string; next_step: string; replayable: boolean;
  details: string; impact: string; remediation: string; proof: Proof | null; history: HistoryEvent[];
};

export type DeadEnd = { id: string; area: string; attempted: string; reason: string; retry_when: string; at: string; by: string };
export type Decision = { id: string; text: string; at: string };

export type Report = {
  report_id: string; document_id: string; content_sha256: string; generated_at: string; schema: string;
  asset: { identity: string; kind: string; base_url: string | null };
  engagement: { client: string; prepared_by: string; reviewed_by: string };
  period: { first: string | null; last: string | null };
  summary: {
    posture: string; overall_risk: string;
    matrix: Record<string, Record<Status, number>>; totals: Record<Status, number>;
  };
  scope: { endpoints: string[]; sessions_needed: number; replays: number; sources: Record<string, number> };
  findings: Finding[]; dead_ends: DeadEnd[]; decisions: Decision[];
  history: { day: string; by: string; what: string }[];
};

export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "info"];
export const UNRESOLVED: Status[] = ["regressed", "open"];
export const CVSS_RANGE: Record<Severity, string> = {
  critical: "9.0–10.0", high: "7.0–8.9", medium: "4.0–6.9", low: "0.1–3.9", info: "0.0",
};
export const FIX_WINDOW: Record<Severity, string> = {
  critical: "0–72 hours", high: "7–14 days", medium: "30 days", low: "60–90 days", info: "No deadline",
};

export const label = (value: string) => value.replaceAll("_", " ");
export const day = (at: string | null) => (at ? new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
export const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const cvssText = (f: Finding) => (f.cvss.score !== null ? f.cvss.score.toFixed(1) : CVSS_RANGE[f.severity] ?? "—");
export const isOpen = (f: Finding) => UNRESOLVED.includes(f.status);

/** One downloaded version of a report, kept so the same document can be had again. */
export type IssuedReport = {
  report_id: string; document_id: string; content_sha256: string; generated_at: string;
  last_downloaded: string; downloads: number; formats: string[];
  client: string; prepared_by: string; reviewed_by: string;
  overall_risk: string; findings: number; unresolved: number;
};
