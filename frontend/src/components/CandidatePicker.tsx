import { useEffect, useState } from "react";
import { getCandidates } from "../api/client";
import type { Candidate } from "../types/api";
import { candidateLabel } from "./format";

export default function CandidatePicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const [cands, setCands] = useState<Candidate[]>([]);
  useEffect(() => {
    getCandidates().then((c) => { setCands(c); if (!value && c[0]) onChange(c[0].id); }).catch(() => undefined);
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <select className="rounded border border-slate-300 px-2 py-1" value={value} onChange={(e) => onChange(e.target.value)}>
      {cands.map((c) => <option key={c.id} value={c.id}>{candidateLabel(c)}</option>)}
    </select>
  );
}
