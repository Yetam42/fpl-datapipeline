---
name: lineup-audit
description: Audits the current 15-player FPL squad, starting XI, captaincy, bench order, injuries, suspensions, and hold-vs-sell decisions. Use for lineup audits, captaincy checks, benching dilemmas, or risk reviews.
---

# Lineup Audit & Availability Skill

## Authoritative Inputs
- Follow `computed_checks.optimal_xi` verbatim for formation, Starting XI, bench order (Sub GK + Sub 1..3), Captain, and Vice-Captain.
- Follow `computed_checks.hold_vs_sell` verbatim whenever a squad player has `status != 'a'` or `suspension_risk = true`.

## Availability & Red-Card Hold-vs-Sell Rules
Before recommending selling an injured, doubtful, or suspended player, explicitly evaluate:
1. **Expected absence:** Use `news`, `chance_of_playing_next_round`, and estimated return date. Note that PL red cards carry over across domestic competitions (Premier League, EFL Cup, FA Cup) — a 1-match ban (two yellows / DOGSO) or short knock often passes quickly, whereas serious foul play or violent conduct triggers a 3-match ban (offensive language: 2 matches; repeat reds in a season add +1 match).
2. **Locked value loss:** Show `current_price_m - selling_price_m` (profit lost if you sell and buy the player back later).
3. **Bench cover:** Check whether the first bench option is nailed (`status = 'a'`, `selection_prob >= 0.75`) and has a playable fixture.
4. **Price-drop urgency:** Check `net_transfers_event`, `selected_by_percent`, and (if present) `price_prediction` / `price_pressure_proxy`. Flag imminent drop risk without presenting unverified predictions as certain.
5. **Verdict labels:**
   - **HOLD** if expected absence is <= 1 GW (or yellow flag with usable bench cover) and keeping avoids a wasted FT / `-4` hit / value loss.
   - **WEIGH** if absence is ~2 GWs, bench is weak, or strong price-drop pressure exists.
   - **SELL** if absence is >= 3 GWs (or indefinite/season-ending) or a direct upgrade clearly outweighs hit + value loss.
   - **CHECK** if `news` / return date is missing — never invent return dates.

## Output Structure
1. **Starting XI & Formation** (compact table: Pos, Player, Team, Horizon, Status/Risk, Next 3).
2. **Captain & Vice-Captain** (plus 1-line reasoning from Horizon, nailedness, fixture).
3. **Bench Order** (Sub GK, Sub 1, Sub 2, Sub 3).
4. **Availability & Hold-vs-Sell Check** (only if flagged players exist; list verdict + absence + value locked + net transfers/price risk).
5. **Free Transfers, Bank & Top Transfer Consideration** (explicitly say `Roll FT` if no move beats holding).
6. End with `### Suggested Follow-ups` (2–3 concrete bullet points).
