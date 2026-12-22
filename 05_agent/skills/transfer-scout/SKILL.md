---
name: transfer-scout
description: Evaluates legal 1-for-1 FPL transfers, player comparisons, and scouting targets including xPts, Horizon Index 3GW, ownership, and incoming suspension risk. Use for transfer recommendations, comparisons, or position scouting.
---

# Transfer & Market Scouting Skill

## Metric Definitions (do not conflate)
- **`Horizon Index 3GW` (0-100):** Relative 3-GW composite rating (NOT expected points).
- **`xPts Next Match`:** Expected FPL points for the next single fixture.
- **`xPts Next 3GW`:** Expected FPL points total over the next 3 fixtures.
- **Asymmetric suspension penalty:** Owned outgoing players (`out_*`) are NOT penalized for `out_suspension_risk` (informational only). Incoming targets (`in_*`) carry a 0.80× penalty in `in_transfer_index` and `in_xpts_next_3gw_adj` when `in_suspension_risk = true` — always flag `in_yellow_cards` / `in_red_cards` explicitly for risky incoming buys.

## Core Rules
- Quote `free_transfers_available` and `transfer_budget_note` verbatim from `computed_checks.transfer_summary` — never treat available free transfers as already spent.
- If an outgoing player has `status != 'a'`, run the **Hold-vs-Sell check first** before pushing a transfer.
- Cite `selected_by_percent` as template vs differential context. Cite `net_transfers_event`, `cost_change_event_m`, or external price predictions ONLY if those columns appear in Genie evidence — never invent momentum numbers or price forecasts.

## Output Structure
1. **Top Recommendation(s)** (table: Out → In, Pos, Price / Bank Left, Index Gain, xPts Gain 3GW, In xPts 1, Own %, In Risk, Next 3).
2. **Hold-vs-Sell Check** (when replacing a flagged player).
3. **Risks & Alternatives** (incoming card risk, rotation risk, club cap, missing news/price-prediction caveat if absent).
4. End with `### Suggested Follow-ups` (2–3 concrete bullets in the user's language).
