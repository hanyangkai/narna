import { useMemo, useState } from "react";

const API_BASE = import.meta.env.VITE_API_URL || "";

type Feature = {
  id: string;
  module: string;
  name: string;
  status: string;
  evidence: string;
  limitation: string;
};

type Summary = {
  generatedAt: string;
  totals: Record<string, number>;
  modules: Record<string, Record<string, number>>;
  tests: Record<string, { passed?: number; failed?: number; total?: number }>;
  securityFindings: Array<{ id: string; severity: string; title: string }>;
  features: Feature[];
};

const STATUSES = ["VERIFIED", "IMPLEMENTED", "PARTIAL", "BROKEN", "UI_ONLY", "BLOCKED", "NOT_IMPLEMENTED"];

export default function QualityCenter() {
  const [token, setToken] = useState("");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [moduleFilter, setModuleFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  const load = async () => {
    setError(null);
    const res = await fetch(`${API_BASE}/v1/quality/summary`, {
      headers: { "X-Narna-Quality-Token": token.trim() },
    });
    if (!res.ok) {
      setSummary(null);
      setError("Quality results are unavailable.");
      return;
    }
    setSummary(await res.json());
  };

  const modules = summary ? Object.keys(summary.modules) : [];
  const rows = useMemo(() => {
    if (!summary) return [];
    return summary.features.filter((row) => {
      if (moduleFilter !== "all" && row.module !== moduleFilter) return false;
      if (statusFilter !== "all" && row.status !== statusFilter) return false;
      return true;
    });
  }, [summary, moduleFilter, statusFilter]);

  return (
    <div style={{ maxWidth: 1100, margin: "0 auto", padding: "32px 16px", fontFamily: "inherit" }}>
      <p>Internal</p>
      <h1>NARNA Quality Center</h1>
      <p>Counts come from the latest audit results. This page is not part of the customer workspace.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void load();
        }}
        style={{ display: "flex", gap: 8, margin: "16px 0" }}
      >
        <input
          type="password"
          value={token}
          onChange={(event) => setToken(event.target.value)}
          placeholder="Quality token"
          aria-label="Quality token"
        />
        <button type="submit">Open results</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {summary && (
        <>
          <p>Last verification: {summary.generatedAt}</p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 12 }}>
            <article><strong>{summary.totals.features}</strong><div>Total features</div></article>
            <article><strong>{summary.totals.VERIFIED}</strong><div>Verified</div></article>
            <article><strong>{(summary.totals.PARTIAL || 0) + (summary.totals.BLOCKED || 0)}</strong><div>Partial / Blocked</div></article>
            <article><strong>{summary.totals.BROKEN}</strong><div>Broken</div></article>
          </div>
          <h2>Module verification</h2>
          <ul>
            {modules.map((name) => {
              const counts = summary.modules[name];
              return (
                <li key={name}>
                  {name}: {counts.VERIFIED || 0} verified of {counts.total || 0}
                  {counts.BROKEN ? `, ${counts.BROKEN} broken` : ""}
                  {counts.BLOCKED ? `, ${counts.BLOCKED} blocked` : ""}
                  {counts.PARTIAL ? `, ${counts.PARTIAL} partial` : ""}
                </li>
              );
            })}
          </ul>
          <h2>Security findings</h2>
          <ul>
            {summary.securityFindings.map((item) => (
              <li key={item.id}>{item.severity} · {item.id} · {item.title}</li>
            ))}
          </ul>
          <h2>Test runs</h2>
          <ul>
            {Object.entries(summary.tests).map(([name, run]) => (
              <li key={name}>{name}: {run.passed ?? "—"} passed, {run.failed ?? "—"} failed</li>
            ))}
          </ul>
          <div style={{ display: "flex", gap: 8, margin: "16px 0" }}>
            <select value={moduleFilter} onChange={(event) => setModuleFilter(event.target.value)} aria-label="Filter by module">
              <option value="all">All modules</option>
              {modules.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter by status">
              <option value="all">All statuses</option>
              {STATUSES.map((status) => <option key={status} value={status}>{status}</option>)}
            </select>
          </div>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th align="left">ID</th>
                <th align="left">Feature</th>
                <th align="left">Status</th>
                <th align="left">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>{row.id}</td>
                  <td>{row.module} · {row.name}<div>{row.limitation}</div></td>
                  <td>{row.status}</td>
                  <td>{row.evidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
