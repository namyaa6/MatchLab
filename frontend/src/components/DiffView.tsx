import { diffWords } from "./diff";

export default function DiffView({ before, after }: { before: string; after: string }) {
  const parts = diffWords(before, after);
  return (
    <div className="space-y-1 text-sm">
      <p className="rounded bg-red-50 p-2">{parts.filter((p) => p.op !== "add").map((p, i) =>
        p.op === "del" ? <del key={i} className="bg-red-200 text-red-900">{p.text}</del> : <span key={i}>{p.text}</span>)}</p>
      <p className="rounded bg-emerald-50 p-2">{parts.filter((p) => p.op !== "del").map((p, i) =>
        p.op === "add" ? <ins key={i} className="bg-emerald-200 text-emerald-900 no-underline">{p.text}</ins> : <span key={i}>{p.text}</span>)}</p>
    </div>
  );
}
