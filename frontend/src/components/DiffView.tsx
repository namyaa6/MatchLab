import { diffWords } from "./diff";

/** Removed text is struck through (red tint); added text is highlighted. Meaning never relies on colour alone. */
export default function DiffView({ before, after }: { before: string; after: string }) {
  const parts = diffWords(before, after);
  return (
    <div className="space-y-2 text-sm">
      <p className="rounded-xl bg-bad-bg p-3"><span className="eyebrow block">Before</span>{parts.filter((p) => p.op !== "add").map((p, i) =>
        p.op === "del" ? <del key={i} className="text-bad line-through">{p.text}</del> : <span key={i}>{p.text}</span>)}</p>
      <p className="rounded-xl bg-ok-bg p-3"><span className="eyebrow block">After</span>{parts.filter((p) => p.op !== "del").map((p, i) =>
        p.op === "add" ? <ins key={i} className="mark font-medium no-underline">{p.text}</ins> : <span key={i}>{p.text}</span>)}</p>
    </div>
  );
}
