---
name: transfer-scout
description: Evaluates legal 1-for-1 FPL transfers, player comparisons, and scouting targets including ownership, net transfers, price predictions, and hold-vs-sell checks for flagged outgoing players. Use for transfer recommendations, comparisons, or position scouting.
---

# Transfer & Market Scouting Skill

## Core Rules
- Always quote `cost_label` (`Free Transfer (0 Pkt. Hit)` vs `-4 Pkt. Hit`) and `remaining_bank_m` verbatim from `computed_checks.transfer_summary`.
- If an outgoing player is injured, doubtful, or suspended, run the **Hold-vs-Sell check first** before pushing a transfer: weigh expected missed GWs (1-match vs 2-match vs 3-match red-card ban, domestic cup carryover, `news`), bench cover, locked selling value (`current_price_m - selling_price_m`), and hit cost.

## Market & Ownership Signals (include when columns exist in Genie evidence)
- **Ownership (`selected_by_percent`):** Classify clearly as template/shield (high ownership) vs differential (low ownership), without inventing exact cutoff claims beyond the retrieved percentage.
- **Transfer momentum (`transfers_in_event`, `transfers_out_event`, `net_transfers_event`):** Highlight accelerating buys or panic sells this gameweek.
- **Price change / prediction:** Cite `cost_change_event` (actual change this GW in £m) and, if available, `predicted_price_delta_pct` + source/timestamp or `price_pressure_proxy`.
  - If no external predictor feed is present, state clearly that only official FPL transfer momentum (`net_transfers_event`) is used as a proxy — never invent percentage predictions.
  - Remind briefly when relevant that official FPL transfer totals include Wildcard/Free Hit transfers (which do not move prices) and flag changes can lock/adjust price thresholds.

## Output Structure
1. **Top Recommendation(s)** (table: Out → In, Pos, Price / Remaining Bank, Hit, Horizon Gain, Net Transfers, Ownership %, Price Signal).
2. **Hold-vs-Sell Check** (when replacing a flagged player).
3. **Risks & Alternatives** (rotation risk, suspension risk, double-up/club cap, price-change timing).
4. End with `### Suggested Follow-ups` (2–3 concrete bullet points).
