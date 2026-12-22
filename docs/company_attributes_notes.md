# Company attributes: how the values were decided

File: `data/fixtures/company_attributes.json` (44 companies, as of 2026-12-22).

14 companies are real (taken from official postings) and were researched from public sources. Each has source links and a short note in its `source` field. The other 30 are synthetic sample companies. Their values are invented to make the filters testable, and each says so in its `source` field.

## Definitions used

**Size** (by headcount, approximate)
- Startup: venture-backed, under 200 employees
- Small: under 200 employees, not venture-backed
- Mid-size: 200 to 5,000 employees
- Large: over 5,000 employees

**Funding stage**
- Early stage: seed to Series A
- Growth: Series B to C
- Late stage: Series D and later
- Other funded: not on the venture ladder (publicly listed, nonprofit, privately held with no venture rounds, private-equity backed, or owned by a parent company)

**Business model**: what the company mainly sells.
- Product: its own software or hardware
- Services: services delivered to customers (training, employment, consulting)
- Marketplace: connects buyers and sellers
- Staffing: places people at other companies
- Global capability centre: an in-house centre run for a parent company
- Hybrid: a real mix of the above

**Customers**: B2B (businesses or governments), B2C (individuals), Both (clearly serves both).

## Caveats on the real companies

- Headcounts come from different sources and dates, and they disagree for several companies. Where they disagree, the `source` note says so.
- Datacor's size is a best estimate: sources range from 49 to 350 employees.
- TOMIA's headcount is from 2022.
- FamPay's latest confirmed funding round is the 2021 Series A.
- Khan Academy uses the employee count from its tax filing; other databases show higher numbers.
- Funding stage for Mercury includes a Series D that was reported in 2026.
- These are research notes from public web sources, not audited facts. Check a value before relying on it for anything important.
