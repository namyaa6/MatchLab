import { useEffect, useState } from "react";
import { getSkillDisplay } from "./api/client";
import { setDisplayNames } from "./lib/display";
import Discover from "./pages/Discover";
import Gaps from "./pages/Gaps";
import Profile from "./pages/Profile";
import { resolveTab, TABS, type Tab } from "./lib/nav";

export default function App() {
  const [tab, setTab] = useState<Tab>(() => {
    const r = resolveTab(window.location.pathname, window.location.hash);
    if (r.redirected) window.history.replaceState(null, "", "/");        // the old Tailor address now lands on Discover
    return r.tab;
  });
  const [cand, setCand] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);      // bumped when the profile changes on another screen
  const [, setNamesReady] = useState(false);
  useEffect(() => { getSkillDisplay().then((m) => { setDisplayNames(m); setNamesReady(true); }).catch(() => undefined); }, []);   // proper casing from the alias data
  const changed = () => setRefreshKey((k) => k + 1);
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:bg-card focus:p-2">Skip to content</a>
      <header className="band border-b border-line">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3">
          <span className="font-serif text-2xl">Match<em>Lab</em></span>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            {TABS.map(([k, label]) => (
              <button key={k} onClick={() => setTab(k)} aria-current={tab === k ? "page" : undefined}
                className={`rounded-full px-4 py-2 text-sm ${tab === k ? "bg-ink font-medium text-page" : "text-ink hover:bg-page"}`}>{label}</button>
            ))}
          </nav>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-5xl px-4 py-8">
        {/* Discover stays mounted so its chips and results survive a visit to another tab */}
        <div hidden={tab !== "discover"}><Discover cand={cand} setCand={setCand} refreshKey={refreshKey} onEditPrefs={() => setTab("profile")} active={tab === "discover"} /></div>
        {tab === "gaps" && <Gaps cand={cand} setCand={setCand} refreshKey={refreshKey} />}
        {tab === "profile" && <Profile cand={cand} setCand={setCand} onChanged={changed} />}
      </main>
    </div>
  );
}
