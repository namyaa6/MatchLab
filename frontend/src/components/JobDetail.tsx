import { useEffect, useState } from "react";
import { getMatch } from "../api/client";
import { COMPONENT_NAMES, explanationLines, fitReason } from "../lib/fit";
import { freshnessText, linkNote, payText, sourceLink } from "../lib/job";
import { reasonText } from "../lib/reasons";
import type { MatchDetail } from "../types/api";
import { placeText } from "./format";
import RequirementChips from "./RequirementChips";
import { Badge, Btn, ErrorBox, Loading, Notice, Section } from "./ui";

const STATUS: Record<string, [string, "ok" | "warn" | "bad"]> = { met: ["Met", "ok"], needs_check: ["Needs a check", "warn"], not_met: ["Not met", "bad"] };

function Breakdown({ m }: { m: MatchDetail }) {
  const c = m.record.component_scores;
  const rows = Object.keys(COMPONENT_NAMES).filter((k) => c[k] != null && c["w_" + k] != null && c["w_" + k]! > 0);
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  if (m.record.fit === null) return <p className="muted text-sm">No score: the posting lists no required skills we could read.</p>;
  return (
    <div className="space-y-3">
      <table className="w-full text-sm">
        <caption className="sr-only">How the fit score is built</caption>
        <thead><tr className="muted text-left text-xs"><th className="py-1 pr-2 font-medium">Part of the fit</th><th className="font-medium">Score</th><th className="font-medium">Weight</th></tr></thead>
        <tbody>{rows.map((k) => (
          <tr key={k} className="border-t border-line"><td className="py-1.5 pr-2">{COMPONENT_NAMES[k]}</td>
            <td>{pct(c[k]!)}</td><td>{pct(c["w_" + k]!)}</td></tr>))}</tbody>
      </table>
      <dl className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {[["Fit (from your evidence)", m.record.fit], ["Search relevance", m.record.rrf_norm], ["Final ranking score", m.record.score]].map(([k, v]) => (
          <div key={k as string} className="band !p-3"><dt className="eyebrow">{k as string}</dt><dd className="font-serif text-2xl">{v == null ? "n/a" : (v as number).toFixed(2)}</dd></div>))}
      </dl>
      <p className="muted text-xs">Final = {Math.round(m.weights.fit * 100)}% fit + {Math.round(m.weights.retrieval * 100)}% search relevance. The fit label uses the fit only; search relevance only affects the order.</p>
    </div>
  );
}

export default function JobDetail({ matchId, onBack, onBuild }: { matchId: string; onBack: () => void; onBuild?: (jobId: string, title: string, candId: string) => void }) {
  const [m, setM] = useState<MatchDetail | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => { setM(null); setErr(null); getMatch(matchId).then(setM).catch(setErr); };
  useEffect(load, [matchId]);   // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-6">
      <Btn quiet small arrow={false} onClick={onBack}>← Back to results</Btn>
      {err !== null && <ErrorBox error={err} onRetry={load} />}
      {!m && err === null && <Loading label="Loading the details…" />}
      {m && m.job && (
        <>
          <header className="space-y-1">
            <p className="eyebrow">{m.job.company}</p>
            <h2 className="text-3xl leading-tight">{m.job.title}</h2>
            <p className="muted text-sm">{placeText(m.job)} · {payText(m.job)} · {m.job.type.replace("_", "-")}</p>
          </header>
          {onBuild && <div className="flex flex-wrap items-center gap-3"><Btn onClick={() => onBuild(m.job!.id, m.job!.title, m.record.candidate_id)}>Build tailored resume</Btn>
            <span className="muted text-sm">A full draft resume for this role, built from your profile. You can edit it and export it as PDF or Word.</span></div>}
          {m.stale && <Notice>This was worked out for an earlier version of your profile. Search again to refresh it.</Notice>}

          <Section title="Fit">
            <div className="card space-y-2">
              <div className="flex flex-wrap items-center gap-2"><Badge tone={["Strong", "Good"].includes(m.record.fit_label) ? "ok" : "warn"}>{m.record.fit_label}</Badge>
                {m.record.limited_requirement_info && <Badge tone="warn">Few requirements listed</Badge>}</div>
              <p className="text-sm">{fitReason(m.record)}</p>
              <ul className="muted space-y-0.5 text-xs">{explanationLines(m.explanation, m.record).map((l, i) => <li key={i}>{l}</li>)}</ul>
            </div>
          </Section>

          <Section title="Score breakdown"><div className="card"><Breakdown m={m} /></div></Section>

          <Section title="Requirements" hint="What the posting asks for, and the evidence in your profile for each.">
            {m.record.requirement_matches.length ? <RequirementChips matches={m.record.requirement_matches} candidateId={m.record.candidate_id} /> : <p className="muted text-sm">The posting lists no requirements we could read.</p>}
          </Section>

          <Section title="Your constraints" hint="How this role did against what you asked for, then the basic checks.">
            <div className="card space-y-3">
              {!m.gate && <p className="muted text-sm">The search that found this role is no longer stored, so its checks can't be shown.</p>}
              {m.gate && m.gate.constraints.length === 0 && <p className="muted text-sm">You hadn't confirmed any filters, so none were applied.</p>}
              {m.gate?.constraints.map((c) => (
                <div key={c.key} className="space-y-1">
                  <div className="flex items-center gap-2"><Badge tone={STATUS[c.status][1]}>{STATUS[c.status][0]}</Badge>
                    <span className="text-sm font-medium">{({ type: "Type", pay: "Paid", min_pay: "Minimum stipend", location: "Location", start_month: "Start month", available_from: "Your availability", company: "Company" } as Record<string, string>)[c.key] ?? "Constraint"}</span></div>
                  {c.reasons.map((r, i) => <p key={i} className="muted pl-1 text-xs">{r.code === "company_mismatch" && r.detail ? r.detail : reasonText(r.code)}</p>)}
                </div>))}
              {m.gate && m.gate.checks.length > 0 && <>
                <h3 className="eyebrow pt-1">Other checks</h3>
                <ul className="space-y-1 text-sm">{m.gate.checks.map((c, i) => <li key={i} className="flex gap-2"><Badge tone={c.severity === "EXCLUDE" ? "bad" : c.severity === "VERIFY" ? "warn" : "neutral"}>{c.severity === "EXCLUDE" ? "Blocks" : c.severity === "VERIFY" ? "Check" : "Note"}</Badge><span>{reasonText(c.code)}</span></li>)}</ul></>}
            </div>
          </Section>

          <Section title="Is it still open?">
            <div className="card space-y-1 text-sm"><p>{freshnessText(m.job)}</p>{m.job.freshness_reason && <p className="muted text-xs">{m.job.freshness_reason}.</p>}</div>
          </Section>

          <Section title="Source">
            <div className="card space-y-2 text-sm">
              <p className="muted">{linkNote(m.job)}</p>
              {(() => {
                const L = sourceLink(m.job);
                if (L.kind === "official") return <a className="btn btn-arrow no-underline" href={L.url!} target="_blank" rel="noreferrer" style={{ color: "var(--page)" }}>{L.label}</a>;
                if (L.kind === "none") return <p className="font-medium">{L.label}</p>;
                return <a href={L.url!} target="_blank" rel="noreferrer">{L.label}</a>;
              })()}
              <p className="muted text-xs">MatchLab never applies for you. You apply on the company's own page.{m.job.fixture_type === "synthetic" ? " This is a sample posting made for testing, so it has no real page." : ""}</p>
            </div>
          </Section>
        </>
      )}
    </div>
  );
}
