import { useState } from "react";
import Discover from "./pages/Discover";
import Gaps from "./pages/Gaps";
import Tailor from "./pages/Tailor";

const TABS = [["discover", "Discover"], ["gaps", "Skill gaps"], ["tailor", "Tailor resume"]] as const;

export default function App() {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("discover");
  const [cand, setCand] = useState("");
  return (
    <div className="mx-auto max-w-4xl p-6">
      <nav className="mb-4 flex gap-1 border-b border-slate-200">
        {TABS.map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)} className={`px-3 py-2 text-sm ${tab === k ? "border-b-2 border-indigo-600 font-semibold text-indigo-700" : "text-slate-600 hover:text-slate-900"}`}>{label}</button>
        ))}
      </nav>
      {/* Discover stays mounted so its results and profile edits survive a visit to another tab */}
      <div hidden={tab !== "discover"}><Discover cand={cand} setCand={setCand} /></div>
      {tab === "gaps" && <Gaps cand={cand} setCand={setCand} />}
      {tab === "tailor" && <Tailor cand={cand} setCand={setCand} />}
    </div>
  );
}
