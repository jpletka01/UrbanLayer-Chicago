# Crime patterns: runbook (master)

How the crime patterns work is run, step by step, and where to pick it up. **Start here** when resuming it, whether you're the coordinator or a step session.

| Read | For |
|---|---|
| `plans/2026-12-11_crime-patterns-prd.md` | The specification (PRD v2.2): what we build, the gates, C3 decisions, C5 work items, C6 approval checklist |
| `decisions/2026-12_crime-patterns.md` | What each step decided and measured (created by the first step that records a decision) |
| This file | Where we are, who runs what, and the close-out checklist |
| The prompt file named in the status table | The prompt that starts a step in a fresh session |

**Closed 2026-12-12.** [Report 1](../plans/2026-12-12_crime-patterns-report-1.md): no-go on all four readings. Steps 0.1 and 0.8–0.11 are **cancelled**, not pending (decision Item 188). Don't start any step from this file unless Jack reopens the work.

## How the work is organized (Jack, 2026-12-11)

- **One fresh session per step,** started from its prompt file, so no session carries another's context. A step session does only its own step, in its own worktree, and ends with a PR.
- **One coordinator session at the head.** It reads this file and the step sessions' reports, starts the next step session(s) when their dependencies are done, relays decisions to Jack, and keeps the table below current. **It does no step work itself** and keeps its own context small. When its conversation gets long, it hands off to a fresh coordinator started from this file.
- **This file on `main` is the source of truth.** Each step's PR updates that step's row (and writes the prompt for any step it unlocks). The coordinator doesn't open PRs of its own, except to record something only Jack did (e.g. "questions sent"), and it batches those.
- **Phase 0 gate (changed by Jack, 2026-12-11):** build steps may start once the PRD-approval box in C6 is ticked by Jack himself. The boxes for counsel named and L1–L5 sent, and Appendix A sent, move to a **launch gate**: they must be ticked before any reading launches, not before Phase 0 work. The coordinator never ticks a box for Jack. After the gate opens, each step is started without further approval, in dependency order, and a finished step starts what it unlocks.

## Status

S = the archiver's first successful pull on the archive host. The calendar rows are S-relative.

| Step | Scope (PRD C5 work items) | Needs first | Can run alongside | Prompt | Status |
|---|---|---|---|---|---|
| — | C6 approval checklist | Jack | — | — | **Closed.** 7 of 9 ticked; counsel and Appendix A gated a launch, and nothing launches |
| — | C5.3 questions out (L1–L5 to counsel; Appendix A to City/CPD) | Jack sends | everything | PRD C4, Appendix A | **Cancelled** (nothing to launch) |
| 0.1 | Archiver + deletion runbook (C5.1–C5.2) | PRD approval (C6); Jack's Hetzner project and server, B2 bucket and scoped key, restic key | 0.2 | `plans/2026-12-11_crime-patterns-phase0-prompt.md` | **Cancelled 2026-12-12** (Item 188) |
| 0.2 | Category tables, location rule hand check, Aug 2024 continuity (C5.4; gates Q2, Q3) | PRD approval (C6) | 0.1 | `plans/2026-12-11_crime-patterns-step-0.2-prompt.md` | **Done 2026-12-12** (PR #313). Q3 passed (cats 1, 2, 3, 5 full history; cat 4 from 2024-08; Item 181). **Q2 passed weakly** on an automated block proxy, 92.4% on 119 of 200, after Jack waived the hand check (Item 185); a small hand check re-opens before any residential/commercial launch |
| 0.3 | Exposure tables, dasymetric allocation, suppression rule, X1–X4 (C5.5) | 0.2 | 0.4 | `plans/2026-12-11_crime-patterns-step-0.3-prompt.md` | **Done 2026-12-11** (Item 183): X4 passes at res 7/8/9; **only category 1 at res 7 passes X1–X3**; category 2 (licenses) passes X1, X2 at res 8 but fails X3; categories 3 and 5 fail; category 4 untestable (5 months). Floors 50/10/50 confirmed. Prompt for 0.5 written here |
| 0.4 | Block footprints, boundary gates B1–B2, sufficiency Q1 (C5.6–C5.7) | 0.2 | 0.3 | `plans/2026-12-11_crime-patterns-step-0.4-prompt.md` | **Done 2026-12-11** (Item 182): B1 passes (≥ 89.9%), **B2 fails everywhere** (raw points too: not the footprints), Q1 36 mo passes at res 8 (cats 1, 3, 4) / res 7 (all), 91 d nowhere; no resolution chosen yet |
| 0.5 | Resolution choice per category (from 0.3 + 0.4), descriptive D1–D3, persistence S1–S2, anomaly A1–A2 (C5.8–C5.9) | 0.3, 0.4 | — | `plans/2026-12-11_crime-patterns-step-0.5-prompt.md` | **Done 2026-12-12** (Item 184): units cat 1/2/5 res 7, cat 3 res 8, cat 4 waits; **D1 and B2 fail everywhere, D2 at every chosen unit, A2 everywhere**; D3 and S1 pass (cats 1, 2, 3, 5), S2 waits for 2025 |
| 0.6 | Forecast harness, sealed test, K, perturbation, stability (C5.10) | 0.5 (uses its flag definition) | — | `plans/2026-12-12_crime-patterns-step-0.6-prompt.md` | **Done 2026-12-12** (Item 186): sealed test scored once; **no outlook case passes O1 or O2** (skill over the best simple rule -49% to +3%, gate +5%), O4 passes, K not testable (2-4 flags); S1, S2, A1 pass |
| 0.7 | Fairness audit F1–F4 + **Report 1** + decision Item (C5.11–C5.12) | 0.6 | — | `plans/2026-12-12_crime-patterns-step-0.7-prompt.md` | **Done 2026-12-12** (Item 187): **all four readings no-go**; audit not run (no passing reading; F3 measured). [Report 1](../plans/2026-12-12_crime-patterns-report-1.md) recommends closing Phase 0. **0.1 and 0.8-0.11: don't start without Jack** |
| 0.8 | Revision buffer measured, replaces the 45-day assumption | 0.1 running ≥ ~90 days | anything | coordinator writes it at S + 90 | **Cancelled 2026-12-12** (Item 188) |
| 0.9 | A3 shadow result + note (C5.13) | 0.1 running; S + 174 at the earliest | anything | coordinator writes it at S + 174 | **Cancelled 2026-12-12** (Item 188) |
| 0.10 | Outlook interim read, 13 origins (C5.14) | S + 210 | anything | coordinator writes it at S + 210 | **Cancelled 2026-12-12** (Item 188) |
| 0.11 | **Report 2**, outlook decision at 26 origins (C5.14) | S + 301 | — | coordinator writes it at S + 301 | **Cancelled 2026-12-12** (Item 188) |

**After Report 1:** any launch is a separate approval by Jack, after legal clearance (PRD C4, C7).

## Working rules (from the PRD)
- Branch from current `main` in a worktree; `main` is protected (`test` + `lint`). **Merge when green and done** (Jack, 2026-11-29). A launch of any reading is never "done" without Jack's separate approval.
- $0 model spend: no Anthropic API calls in builds, tests or analysis.
- Server and host commands go through Jack, as exact commands. Never touch production (`docker-compose.prod.yml`, the prod host).
- No secrets and no raw crime data in git (public repo). Results go in decision Items and `eval/results/`.
- Tests are hermetic (mock Socrata; the conftest network guard stays).
- The PRD's facts measured on 2026-12-11 aren't re-measured unless a step depends on a change.
- The gate thresholds in PRD C5 are frozen (C3 decision 11). Changing one needs Jack and a new decision Item.

## Step close-out checklist
Run this when a step is finished, before stopping:
1. **Decisions:** add the step's Item(s) to `decisions/2026-12_crime-patterns.md` (decision, alternatives, evidence, numbers, revisit-if) and its line in `decisions/README.md`.
2. **Status:** update this step's row in the table above (Done, date, PR, the gate results in one line).
3. **Next prompts:** write the prompt file for each step this one unlocks (`plans/2026-12-11_crime-patterns-step-<n>-prompt.md`): goal, what to read, scope, acceptance (the PRD gates it decides), open questions for Jack, the rules above, and this checklist.
4. **Manifest:** the `claude-context/README.md` line if a doc was added.
5. **PR:** one PR with the step's work and these docs; merge when green and done.
6. **Report:** end with a short report for the coordinator: what passed or failed, the PR, what's unlocked, and anything Jack must decide. Then stop. Don't start the next step here.
