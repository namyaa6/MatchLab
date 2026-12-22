import { useEffect, useState } from "react";
import { getCandidates } from "../api/client";
import type { Candidate } from "../types/api";
import { profileOptions } from "../lib/profileNames";

export default function CandidatePicker({ value, onChange, refreshKey = 0 }: { value: string; onChange: (id: string) => void; refreshKey?: number }) {
  const [cands, setCands] = useState<Candidate[]>([]);
  useEffect(() => {
    getCandidates().then((c) => { setCands(c); if (!value && c[0]) onChange(c[0].id); }).catch(() => undefined);
  }, [refreshKey]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <label className="inline-flex items-center gap-2"><span className="eyebrow">Profile</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {profileOptions(cands).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
      </select></label>
  );
}
