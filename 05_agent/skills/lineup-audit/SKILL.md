---
name: lineup-audit
description: Audits the current 15-player FPL squad, starting XI, captaincy, bench order, injuries, suspensions, and hold-vs-sell decisions. Use for lineup audits, captaincy checks, benching dilemmas, or risk reviews.
---

# Lineup Audit & Availability Skill

## Metric Definitions (do not conflate)
- **`xPts Next Match`:** Poisson expected FPL points for the NEXT SINGLE fixture (`Next 1 Opponent`). Primary metric for Starting XI, Captain/VC, and Bench order.
- **`xPts Next 3GW`:** Poisson expected FPL points TOTAL over the next 3 fixtures.
- **`Horizon Index 3GW` (0-100):** Relative 3-GW composite rating (form, per-90 stats, 3-GW fixture multiplier, nailedness). NEVER call it expected points.
- **`Suspension Risk`:** Informational only for owned players — it does NOT penalize their `Horizon Index 3GW` or `xPts`. Do NOT recommend selling an owned player solely because of yellow-card accumulation risk.

## Authoritative Inputs
- Follow `computed_checks.optimal_xi` verbatim for formation, Starting XI, bench order (Sub GK + Sub 1..3), Captain, Vice-Captain, and `changes_vs_current`.
- Follow `computed_checks.hold_vs_sell` verbatim for flagged (`status != 'a'`) squad players.
- Follow `computed_checks.transfer_summary` verbatim (`free_transfers_available` and `transfer_budget_note` — never interpret available FTs as already used).

## Availability & Red-Card Hold-vs-Sell Rules
Before recommending selling an injured, doubtful, or suspended player (`status != 'a'`), evaluate:
1. **Expected absence:** Use `news`, `chance_of_playing`, and return date if present. Red cards carry over across domestic competitions (PL, EFL Cup, FA Cup): 1-match ban (two yellows / DOGSO), 2 matches (offensive language), 3 matches (serious foul play / violent conduct; +1 per repeat red in same season).
2. **Locked value loss:** Show `current_price_m - selling_price_m`.
3. **Bench cover:** Check whether Sub 1/2 are fit (`status = 'a'`) with decent `xPts Next Match`.
4. **Market/price urgency:** Cite `selected_by_percent`, and only cite `net_transfers_event` / price predictions if actually present in evidence.
5. **Verdicts:** `HOLD` (<= 1 GW out or usable bench cover), `WEIGH` (~2 GWs / weak bench / heavy drop risk), `SELL` (>= 3 GWs or clear upgrade), `CHECK` (if `news` / return date is missing — never invent dates).

## Output Structure
1. **Starting XI & Formation** (table: Pos, Player, Team, Next 1, xPts 1, xPts 3GW, Index 3GW, Status/Risk, Next 3).
2. **Changes vs Current Lineup** (explicitly answer player-specific bench questions via `changes_vs_current`).
3. **Captain & Vice-Captain** (reasoning from `xPts Next Match`, nailedness, `Next 1 Opponent`).
4. **Bench Order** (Sub GK, Sub 1, Sub 2, Sub 3).
5. **Availability & Hold-vs-Sell Check** (only if `status != 'a'` players exist).
6. **Free Transfers, Bank & Top Transfer Consideration** (include `in_suspension_risk` / `in_yellow_cards` for incoming targets).
7. End with `### Suggested Follow-ups` (2–3 concrete bullets in the user's language).
