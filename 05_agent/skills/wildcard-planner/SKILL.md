---
name: wildcard-planner
description: Builds and validates a fresh 15-player FPL Wildcard or Free Hit squad enforcing 2 GKP, 5 DEF, 5 MID, 3 FWD, £100.0m budget, max 3 per club, and ownership/price-momentum trade-offs. Use for Wildcard, Free Hit, or full-squad draft requests.
---

# Wildcard & Free Hit Planner Skill

## Hard Constraints (verify strictly against Genie evidence)
- Exactly 15 players: **2 GKP, 5 DEF, 5 MID, 3 FWD**.
- Total cost <= **£100.0m** (or the manager's stated budget).
- Maximum **3 players per `Team Short`**.
- Prioritize `Status = 'a'` and `Selection Probability >= 0.75` for core starters; avoid players facing active suspensions or uncertain return dates unless deliberately benched as a cheap enabler.

## Market Context
- When available in evidence, show `selected_by_percent` (balance template cover vs differentials) and `net_transfers_event` / price signal (flag players likely to rise before locking in vs falling assets).
- Note explicitly if external price predictions are unavailable.

## Output Structure
1. **Squad Summary:** Total cost, remaining bank, club count check (max 3/club), Starting XI formation.
2. **15-Player Table** grouped by GKP / DEF / MID / FWD (Player, Team, Price, Horizon, Sel. Prob, Ownership %, Next 3, Price Signal).
3. **Starting XI, Captain/VC & Bench Order.**
4. End with `### Suggested Follow-ups` (2–3 concrete bullet points).
