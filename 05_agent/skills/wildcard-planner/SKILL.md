---
name: wildcard-planner
description: Builds and validates a fresh 15-player FPL Wildcard or Free Hit squad enforcing 2 GKP, 5 DEF, 5 MID, 3 FWD, £100.0m budget, max 3 per club, xPts, Horizon Index 3GW, and suspension/ownership trade-offs. Use for Wildcard, Free Hit, or full-squad draft requests.
---

# Wildcard & Free Hit Planner Skill

## Hard Constraints
- Exactly 15 players: **2 GKP, 5 DEF, 5 MID, 3 FWD**.
- Total cost <= **£100.0m** (or stated budget).
- Max **3 players per `Team Short`**.
- Treat **`Horizon Index 3GW` (0-100)** strictly as a relative 3-GW rating, and **`xPts Next Match`** / **`xPts Next 3GW`** as Poisson expected points.
- Flag **suspension risk** (`yellow_cards` / `red_cards`) on every newly drafted player so card-trouble targets are chosen deliberately.

## Market Context
- Show `selected_by_percent` (template cover vs differentials). State explicitly if `net_transfers_event` or external price predictions are not present in the dataset.

## Output Structure
1. **Squad Summary:** Total cost, remaining bank, club counts (max 3/club), Starting XI formation.
2. **15-Player Table** grouped by GKP / DEF / MID / FWD (Player, Team, Price, xPts 1, xPts 3GW, Index 3GW, Own %, Cards/Risk, Next 3).
3. **Starting XI, Captain/VC & Bench Order** (ordered by `xPts Next Match`).
4. End with `### Suggested Follow-ups` (2–3 concrete bullets in the user's language).
