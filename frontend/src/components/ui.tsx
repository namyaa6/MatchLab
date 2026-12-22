import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { friendlyError } from "../lib/errors";

/** Page heading with exactly one italic word: <Heading before="Roles that fit what you've" em="shown" /> */
export function Heading({ before = "", em, after = "", as: Tag = "h1" }: { before?: string; em: string; after?: string; as?: "h1" | "h2" }) {
  const size = Tag === "h1" ? "text-3xl sm:text-4xl" : "text-2xl";
  return <Tag className={`${size} leading-tight`}>{before}{before && " "}<em>{em}</em>{after && " "}{after}</Tag>;
}

export function Btn({ quiet, small, arrow = true, className = "", ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { quiet?: boolean; small?: boolean; arrow?: boolean }) {
  return <button {...p} className={`btn ${arrow ? "btn-arrow" : ""} ${quiet ? "btn-quiet" : ""} ${small ? "btn-sm" : ""} ${className}`} />;
}

export const Loading = ({ label = "Loading…" }: { label?: string }) => (
  <p role="status" className="card muted flex items-center gap-3"><span aria-hidden className="inline-block h-3 w-3 animate-pulse rounded-full bg-accent" />{label}</p>
);

export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="card text-center"><p className="font-serif text-xl">{title}</p>{children && <p className="muted mt-1 text-sm">{children}</p>}</div>
);

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-card)] border border-[var(--bad)] bg-bad-bg px-4 py-3 text-sm text-bad">
      <span>{friendlyError(error)}</span>
      {onRetry && <Btn quiet small arrow={false} onClick={onRetry}>Try again</Btn>}
    </div>
  );
}

export const Notice = ({ children }: { children: ReactNode }) => (
  <p role="status" className="rounded-[var(--radius-card)] border border-line bg-highlight px-4 py-3 text-sm text-ink">{children}</p>
);

const TONES = { ok: "bg-ok-bg text-ok", warn: "bg-warn-bg text-warn", bad: "bg-bad-bg text-bad", neutral: "bg-neutral-bg text-neutral" } as const;
export const Badge = ({ tone = "neutral", children }: { tone?: keyof typeof TONES; children: ReactNode }) => (
  <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${TONES[tone]}`}>{children}</span>
);

export const Section = ({ title, hint, count, children, id, headingRef }: { title: string; hint?: string; count?: number; children: ReactNode; id?: string; headingRef?: Ref<HTMLHeadingElement> }) => (
  <section className="space-y-3" aria-label={title} id={id}>
    <div><h2 ref={headingRef} tabIndex={-1} className="text-2xl">{title}{count !== undefined && <span className="muted ml-2 font-sans text-base">{count}</span>}</h2>
      {hint && <p className="muted text-sm">{hint}</p>}</div>
    {children}
  </section>
);
