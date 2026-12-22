# MatchLab demo script (3 to 4 minutes)

Read the **Say** lines aloud; do the **Click** lines as you go. Use the profile **redacted_real**. Before recording: start the backend (no `--reload`) and the frontend, open http://localhost:5173, and have a dummy contact header ready (Name: `Sample Person`, Email: `sample@example.invalid`, no phone). Do not type any real contact details on screen.

**1. Search from plain words (about 30 s)**
- Click: on Discover pick the profile `redacted_real`. In the search box type `paid AI internship, remote within India` and press Search.
- Say: "I type what I want in plain words. MatchLab reads it into filters, but it does not apply any of them until I confirm."

**2. Confirm the chips (20 s)**
- Click: the suggested chips (Internship, Paid, Remote within India) appear as Suggested. Press Confirm all, then Update results.
- Say: "Suggestions only become hard filters once I confirm them. Now the list is gated by my own rules."

**3. A ruled-out list with reasons (30 s)**
- Click: open the Ruled out section and expand a few rows.
- Say: "Nothing is hidden. Every job that was ruled out says why: closed, wrong region, not paid. Jobs where the posting is silent, for example no stated pay, go to a separate needs-verification group instead of being guessed."

**4. Saved preferences and company filters (40 s)**
- Click: open Preferences, choose a company size such as Startup, press Save preferences, then Read my search.
- Say: "Standing preferences like cities, company size and funding are saved with my profile. They arrive already confirmed, and Applied filters shows exactly what is in force. Company details come from a file where real companies carry a source link and sample ones are marked as invented."

**5. Skill gaps (30 s)**
- Click: open Skill gaps from the menu.
- Say: "This shows which skills I lack most often across the jobs I am eligible for. A skill counts as missing only if I confirm I lack it; otherwise it is unknown."

**6. Job detail (30 s)**
- Click: go back to Discover and open a job with a Good or Strong fit.
- Say: "For each required skill I see the state, supported, partial, unknown or missing, with the exact line of my resume that backs it. The fit label comes from this evidence only."

**7. Build tailored resume and a refused skill (50 s)**
- Click: press Build tailored resume. In the contact header type the dummy values. In a bullet, try adding a skill that this project never used (for example append "Kubernetes").
- Say: "The draft follows my resume's layout. If I try to add a skill to a bullet whose project never used it, the editor refuses and shows the reason. A skill can only go where the same project or role already shows it. Numbers, employers and dates can't be invented either."

**8. Save and export (20 s)**
- Click: Save draft, then Export PDF (then Export Word if time allows).
- Say: "The draft is saved apart from my profile, and exports land in a folder that git ignores. My contact details stay in the local database."

**9. Evaluation, one sentence (10 s)**
- Say: "On ten test queries the gates agree with the answer key, but that is a consistency check; no ranking order wins consistently, and I claim no improvement. The numbers and every disagreement are in docs/EVALUATION.md."

After recording: delete the exported files in `data/private/exports/` if you do not want them kept.
