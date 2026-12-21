import { useState } from "react";
import { Activity, AlertTriangle, ArrowUpRight, ClipboardList, Download, RefreshCw, ScanEye } from "lucide-react";
import { showRecord, showAlert } from "../lib/navigation";
import LocalLink from "../components/LocalLink";
import PageControls from "../components/PageControls";
import { Button } from "../components/ui/button";
import type { OfficerWorkspaceSession as Session } from "../components/OfficerAccess";
import { getOverview, getReviews, listRegistrations, readiness, type Overview } from "../lib/api";
import { useRead, useSessionView } from "../lib/workflow";

const human = (value: string) => value.replaceAll("_", " ").toLowerCase().replace(/^./, c => c.toUpperCase());
const when = (value: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z").toLocaleString();
function Trend({ trend }: Pick<Overview, "trend">) {
  const peak = Math.max(...trend.map(row => row.count));
  return <section className="panel"><h2>Registration trend</h2><p>Last 14 days · UTC</p>
    {!peak ? <p>No registrations in this period.</p> : <div className="trend">
      {trend.map(row => <div key={row.date} title={row.date} aria-label={`${row.date} • ${row.count} registrations`}>
        <strong>{row.count}</strong><i style={{ height: (row.count / peak) * 112 }} /><small>{row.date.slice(-2)}</small>
      </div>)}
    </div>}
    <small>{trend[0].date} – {trend.at(-1)?.date}</small>
  </section>;
}

function Values({ heading, values }: { heading: string; values: Record<string, number | string> }) {
  return <section className="panel"><h2>{heading}</h2>
    {!Object.keys(values).length && <p>No observations yet.</p>}
    <dl>{Object.entries(values).map(([key, value]) => <div key={key}><dt>{key.includes("_") ? human(key) : key}</dt><dd>{value}</dd></div>)}</dl>
  </section>;
}

function exportReport(data: Overview) {
  const { counts, processing, failures, matching, comparisons, trend, threshold, algorithm, format } = data;
  const aggregate = { generated: new Date().toISOString(), scope: "Academic workspace • live counts only",
    counts, processing, failures, matching, comparisons, trend, threshold, algorithm, format };
  const anchor = document.createElement("a");
  anchor.download = "irisvote-aggregate.json";
  anchor.href = URL.createObjectURL(new Blob([JSON.stringify(aggregate, null, 2)], { type: "application/json" }));
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
}

export function Reports({ access_token, officer, view, path, expires_at, onUnauthorized }: Session & { path: string }) {
  const summary = useRead(path, signal => getOverview(access_token, signal), onUnauthorized);
  const health = useRead("ready", readiness, onUnauthorized);
  const data = summary.data;
  if (summary.error) return <p role="alert">{summary.error.message} <Button onClick={summary.reload}>Reload</Button></p>;
  if (!data) return <p role="status">Loading workspace…</p>;
  const { counts: c, processing, trend } = data;
  const analytics = path === "/analytics";
  const canWrite = officer.role !== "VIEWER";
  const total = c.total_iris_enrollments;
  const success = processing.PROCESSED ?? 0;
  const status = health.pending ? "Checking…" : health.data ? "System ready" : "Readiness unconfirmed";
  const cards = [
    ["Registrations", c.total_registrations, ClipboardList],
    ["Successful enrollments", success, ScanEye],
    ["Failed enrollments", processing.FAILED ?? 0, AlertTriangle],
    ["Duplicate alerts", c.total_duplicate_alerts, Activity],
  ] as const;
  return <>
    <div className="toolbar">
      <span className={health.data ? "badge" : "badge amber"}><Activity size={15}/> {status}</span>
      <Button className="secondary" onClick={() => { summary.reload(); health.reload(); }}><RefreshCw size={15}/> Refresh</Button>
      {analytics ? <Button onClick={() => exportReport(data)}><Download size={16}/> Export totals</Button>
        : canWrite && <LocalLink className="iv-button" href="/register">New registration <ArrowUpRight size={16}/></LocalLink>}
    </div>
    {path === "/settings" ? <div className="two">
      <Values heading="Service status" values={{ "Readiness": status, Database: data.database,
        Workspace: data.disposable ? "Disposable demo" : "Development", Algorithm: data.algorithm, "Template format": data.format,
        "Match threshold": data.threshold.toFixed(4), "Candidate limit": data.gallery_limit }} />
      <section className="panel"><h2>Session and access</h2>
        <p>{officer.full_name} · {officer.role}</p><p>Session expires {when(expires_at)}. Reloading signs you out.</p>
        <p>Server settings are read-only here. A lower Hamming distance indicates greater similarity. The threshold is provisional.</p>
        {officer.role === "ADMIN" && <LocalLink href="/officers">Manage officers</LocalLink>}
      </section>
    </div> : <>
      <div className="stats">{cards.map(([title,n,Icon]) =>
        <article key={title}><Icon size={20}/><span>{title}</span><strong>{n.toLocaleString()}</strong></article>)}</div>
      <div className="two">
        <Trend trend={trend}/>
        <Values heading="Investigations" values={{ "Pending review": c.pending_review_alerts, "Under review": c.under_review_alerts,
          Escalated: c.escalated_alerts, Dismissed: c.dismissed_alerts, "Referred for follow-up": c.confirmed_potential_duplicate_alerts,
          "Resolved (dismissed + referred)": c.resolved }}/>
        {!analytics && canWrite && <section className="panel"><h2>Recent registrations</h2>
          {!data.recent.length && <p>No registrations yet. <LocalLink href="/register">Create the first record</LocalLink></p>}
          {data.recent.map(r => <LocalLink className="row" key={r.id} href="/iris-enrollment" onClick={() => showRecord(view, r.synthetic_voter_id)}>
            <code>{r.synthetic_voter_id}</code><small>{when(r.created_at)}</small><ArrowUpRight size={16}/></LocalLink>)}
        </section>}
        {!analytics && <section className="panel"><h2>Recent alerts</h2>
          {!data.alerts.length && <p>No active comparisons have raised an alert.</p>}
          {data.alerts.map(a => <LocalLink className="row" key={a.id} href="/duplicate-review" onClick={() => showAlert(view,a.id)}>
            <code>#{a.id} · {a.eye_side}</code><span>{a.score.toFixed(4)}</span><small>{human(a.status)}</small><ArrowUpRight size={16}/></LocalLink>)}
        </section>}
        <Values heading="Image processing" values={{Attempts: total, "Success rate": total ? (success*100/total).toFixed(1)+"%" : "No attempts", "Stored comparisons": data.comparisons}} />
        {analytics && <><Values heading="Failure reasons" values={data.failures}/><Values heading="Matching outcomes" values={data.matching}/></>}
      </div>
      <p>Counts reflect retained records and current alerts. Processing success measures image usability, not recognition accuracy.</p>
    </>}
  </>;
}

export function Records({ access_token, onUnauthorized, view }: Session) {
  const [{ search, cursors }, set] = useSessionView(view, "records", { search: "", cursors: [] as number[] });
  const query = useRead(JSON.stringify([search,cursors]), signal => listRegistrations(access_token,
    { search, before: cursors.at(-1), limit: 21, signal }), onUnauthorized);
  return <section className="panel">
    <label>Search synthetic IDs<input maxLength={9} placeholder="IV-" value={search}
      onChange={e => set({ search: e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ""), cursors: [] })}/></label>
    {query.pending ? <p role="status">Loading records…</p> : query.error ? <p role="alert">{query.error.message} <Button onClick={query.reload}>Reload</Button></p>
      : !query.data?.length ? <p>No registrations found.</p>
        : query.data.slice(0,20).map(r => <LocalLink className="row" href="/iris-enrollment" key={r.id} onClick={() => showRecord(view,r.synthetic_voter_id)}>
          <code>{r.synthetic_voter_id}</code><span>#{r.id}</span><span>Enrollment history ↗</span></LocalLink>)}
    <PageControls label="Record pages" cursors={cursors} next={query.data?.[20] ? query.data[19].id : undefined} onChange={cursors => set({search,cursors})}/>
  </section>;
}

export function Audit({ access_token, onUnauthorized, view, officer }: Session) {
  const [cursors, set] = useState<number[]>([]);
  const query = useRead(JSON.stringify(cursors), signal => getReviews(access_token, { signal, before: cursors.at(-1) }), onUnauthorized);
  return <section className="panel"><h2>Review decisions</h2>
    {officer.role === "ADMIN" && <p><LocalLink href="/officers">Account history</LocalLink> · <LocalLink href="/duplicate-review">Deletion archive in investigations</LocalLink></p>}
    {query.pending ? <p role="status">Loading decisions…</p> : query.error ? <p role="alert">{query.error.message} <Button onClick={query.reload}>Reload</Button></p>
      : !query.data?.length ? <p>No live review decisions recorded.</p>
        : query.data.slice(0,20).map(r => <article className="event" key={r.id}>
          <LocalLink href="/duplicate-review" onClick={() => showAlert(view,r.alert_id)}>Alert #{r.alert_id}</LocalLink>
          <strong> {human(r.previous_status)} → {human(r.new_status)}</strong>
          <p>{r.note}</p><small>{r.reviewer ?? "Historical officer"} · {when(r.created_at)}</small></article>)}
    <PageControls label="Review pages" cursors={cursors} next={query.data?.[20] ? query.data[19].id : undefined} onChange={set}/>
  </section>;
}
