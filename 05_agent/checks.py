"""Deterministische FPL-Regelpruefung, Startelf-Optimierung und Grounding-Checks."""

from __future__ import annotations

import math
import re
from typing import Any

LEGAL_FORMATIONS: list[tuple[int, int, int]] = [
    (d, m, f)
    for d in range(3, 6)
    for m in range(2, 6)
    for f in range(1, 4)
    if d + m + f == 10
]
HARD_OUT_STATUSES = {"i", "s", "u", "n"}


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")


def _row_norm(row: dict[str, Any]) -> dict[str, Any]:
    return {_norm_key(k): v for k, v in row.items()}


def _get(nrow: dict[str, Any], *aliases: str, default: Any = None) -> Any:
    for alias in aliases:
        nk = _norm_key(alias)
        if nk in nrow and nrow[nk] is not None and nrow[nk] != "":
            return nrow[nk]
    return default


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    cleaned = str(val).strip().lower().replace("£", "").replace("m", "").replace(",", "")
    if cleaned in {"", "none", "null", "nan"}:
        return None
    try:
        parsed = float(cleaned)
        return parsed if math.isfinite(parsed) else None
    except ValueError:
        return None


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val).strip().lower() in {"true", "1", "yes", "t", "y"}


def _norm_pos(val: Any) -> str:
    p = str(val or "").strip().upper()
    return "GKP" if p == "GK" else p


def detect_evidence_kind(rows: list[dict[str, Any]]) -> str:
    """Erkennt den Tabellentyp eines Genie-Result-Sets anhand der Spaltennamen."""
    if not rows:
        return "empty"
    keys = set(_row_norm(rows[0]).keys())
    if {"out_name", "in_name"} <= keys:
        return "transfers"
    if keys & {"squad_slot", "is_starter", "is_current_squad", "selling_price_m", "selling_price"}:
        return "my_squad"
    if "gameweek_id" in keys and keys & {"gw_points", "net_gw_points", "overall_rank"}:
        return "history"
    if "player_name" in keys and keys & {"position", "horizon_index_3gw", "goals_prevented"}:
        return "scouting"
    return "other"

def _effective_next_match_xpts(p: dict[str, Any]) -> float:
    base = (
        p["xpts_next_match"]
        if p.get("xpts_next_match") is not None
        else ((p.get("horizon_index_3gw") or 0.0) / 10.0)
    )
    if p.get("status") == "d" and p.get("selection_prob") is not None:
        return round(base * p["selection_prob"], 4)
    return base


def _player_sort_key(p: dict[str, Any]) -> tuple[int, float, float, float, float]:
    avail_rank = 0 if p.get("status") in HARD_OUT_STATUSES else 1
    return (
        avail_rank,
        _effective_next_match_xpts(p),
        p["horizon_index_3gw"] if p.get("horizon_index_3gw") is not None else -1.0,
        p["selection_prob"] if p.get("selection_prob") is not None else 0.0,
        p["current_form"] if p.get("current_form") is not None else 0.0,
    )


def optimize_starting_xi(squad_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Berechnet deterministisch die beste valide FPL-Formation, Bank und Kapitaene."""
    seen: set[tuple[str, str, str]] = set()
    players: list[dict[str, Any]] = []
    bank_m: float | None = None
    free_transfers: int | None = None
    available_chips: str | None = None

    for raw in squad_rows:
        nr = _row_norm(raw)
        if bank_m is None:
            bank_m = _to_float(_get(nr, "bank_m", "bank"))
        if free_transfers is None:
            ft_val = _to_float(_get(nr, "free_transfers"))
            if ft_val is not None:
                free_transfers = int(round(ft_val))
        if available_chips is None:
            chips_val = _get(nr, "available_chips")
            if chips_val is not None:
                available_chips = str(chips_val)

        name = str(_get(nr, "player_name", default="")).strip()
        pos = _norm_pos(_get(nr, "position"))
        team = str(_get(nr, "team_short", default="")).strip().upper()
        if not name or not pos:
            continue
        sig = (name.lower(), pos, team)
        if sig in seen:
            continue
        seen.add(sig)

        players.append(
            {
                "name": name,
                "position": pos,
                "team": team,
                "is_starter": _to_bool(_get(nr, "is_starter", default=False)),
                "status": str(_get(nr, "status", default="a")).strip().lower(),
                "suspension_risk": _to_bool(_get(nr, "suspension_risk", default=False)),
                "selection_prob": _to_float(_get(nr, "selection_prob", "selection_probability")),
                "current_form": _to_float(_get(nr, "current_form")),
                "selling_price_m": _to_float(_get(nr, "selling_price_m", "selling_price")),
                "current_price_m": _to_float(_get(nr, "current_price_m", "current_price")),
                "next_3": _get(nr, "next_3_opponents", "next_3"),
                "next_3_fdr": _to_float(_get(nr, "next_3_fdr", "next_3_avg_fdr")),
                "horizon_index_3gw": _to_float(_get(nr, "horizon_index_3gw")),
                "xpts_next_match": _to_float(_get(nr, "xpts_next_match")),
                "xpts_next_3gw": _to_float(_get(nr, "xpts_next_3gw")),
                "selected_by_percent": _to_float(_get(nr, "selected_by_percent")),
                "yellow_cards": _to_float(_get(nr, "season_yellow_cards", "yellow_cards")),
                "red_cards": _to_float(_get(nr, "season_red_cards", "red_cards")),
                "chance_of_playing": _to_float(_get(nr, "chance_of_playing", "chance_of_playing_next_round")),
                "next_1": _get(nr, "next_1_opponent", "next_1"),
            }
        )

    issues: list[str] = []
    counts = {p: sum(1 for pl in players if pl["position"] == p) for p in ("GKP", "DEF", "MID", "FWD")}
    if len(players) != 15:
        issues.append(f"Erwartet 15 Kader-Spieler, erhalten: {len(players)}.")

    by_pos: dict[str, list[dict[str, Any]]] = {
        pos: sorted([pl for pl in players if pl["position"] == pos], key=_player_sort_key, reverse=True)
        for pos in ("GKP", "DEF", "MID", "FWD")
    }

    has_horizon = any(pl["horizon_index_3gw"] is not None or pl["xpts_next_match"] is not None for pl in players)
    risk_flags: list[dict[str, Any]] = []
    for pl in players:
        reasons: list[str] = []
        if pl["status"] != "a":
            reasons.append(f"Status '{pl['status']}'")
        if pl["suspension_risk"]:
            reasons.append("Suspension Risk")
        if pl["selection_prob"] is not None and pl["selection_prob"] < 0.75:
            reasons.append(f"Selection Prob {pl['selection_prob']:.2f} < 0.75")
            if pl["horizon_index_3gw"] is not None and pl["horizon_index_3gw"] < 30.0:
                reasons.append(f"Horizon Index {pl['horizon_index_3gw']:.1f} < 30.0")
        if reasons:
            risk_flags.append({"name": pl["name"], "team": pl["team"], "position": pl["position"], "reasons": reasons})

    result: dict[str, Any] = {
        "ok": len(players) == 15 and counts == {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3},
        "player_count": len(players),
        "position_counts": counts,
        "bank_m": bank_m,
        "free_transfers": free_transfers,
        "available_chips": available_chips,
        "risk_flags": risk_flags,
        "issues": issues,
    }

    if not has_horizon or len(by_pos["GKP"]) < 1 or len(by_pos["DEF"]) < 3 or len(by_pos["MID"]) < 2 or len(by_pos["FWD"]) < 1:
        if not has_horizon:
            issues.append("Horizon Index 3GW fehlt in den Squad-Rows; keine automatische XI-Optimierung moeglich.")
        return result

    best_tuple: tuple[float, float, float] | None = None
    best_formation: tuple[int, int, int] | None = None
    best_xi: list[dict[str, Any]] = []

    for d_cnt, m_cnt, f_cnt in LEGAL_FORMATIONS:
            if len(by_pos["DEF"]) < d_cnt or len(by_pos["MID"]) < m_cnt or len(by_pos["FWD"]) < f_cnt:
                continue
            xi = by_pos["GKP"][:1] + by_pos["DEF"][:d_cnt] + by_pos["MID"][:m_cnt] + by_pos["FWD"][:f_cnt]
            available_xi = [p for p in xi if p["status"] not in HARD_OUT_STATUSES]
            score = (
                len(available_xi),
                round(sum(_effective_next_match_xpts(p) for p in available_xi), 4),
                round(sum((p["horizon_index_3gw"] or 0.0) for p in available_xi), 4),
                round(sum((p["current_form"] or 0.0) for p in available_xi), 4),
            )
            if best_tuple is None or score > best_tuple:
                best_tuple = score
                best_formation = (d_cnt, m_cnt, f_cnt)
                best_xi = xi

            if best_formation is None:
                issues.append("Keine valide FPL-Formation aus den vorhandenen Zeilen bildbar.")
                return result

            xi_ids = {(p["name"].lower(), p["position"], p["team"]) for p in best_xi}
            bench_gkp = [p for p in by_pos["GKP"] if (p["name"].lower(), p["position"], p["team"]) not in xi_ids]
            bench_outfield = sorted(
                [p for p in players if p["position"] != "GKP" and (p["name"].lower(), p["position"], p["team"]) not in xi_ids],
                key=_player_sort_key,
                reverse=True,
            )

            cap_candidates = sorted(
                [p for p in best_xi if p["status"] not in HARD_OUT_STATUSES] or best_xi,
                key=lambda p: (
                    1 if (p["status"] == "a" and (p["selection_prob"] is None or p["selection_prob"] >= 0.75)) else 0,
                    p["horizon_index_3gw"] if p["horizon_index_3gw"] is not None else -1.0,
                    p["selection_prob"] if p["selection_prob"] is not None else 0.0,
                    p["current_form"] if p["current_form"] is not None else 0.0,
                ),
                reverse=True,
            )

            current_xi = [p["name"] for p in players if p["is_starter"]]
            current_bench = [p["name"] for p in players if not p["is_starter"]]
            rec_xi_set = {p["name"] for p in best_xi}
            cur_xi_set = set(current_xi)

            result.update(
                {
                    "formation": f"{best_formation[0]}-{best_formation[1]}-{best_formation[2]}",
                    "starting_xi_xpts_next_match_sum": round(
                        sum(_effective_next_match_xpts(p) for p in best_xi if p["status"] not in HARD_OUT_STATUSES), 2),
                    "starting_xi_horizon_index_sum": round(
                        sum((p["horizon_index_3gw"] or 0.0) for p in best_xi if p["status"] not in HARD_OUT_STATUSES), 1),
                    "starting_xi": best_xi,
                    "bench_gkp": bench_gkp[:1],
                    "bench_outfield": bench_outfield[:3],
                    "captain": cap_candidates[0]["name"] if cap_candidates else None,
                    "vice_captain": cap_candidates[1]["name"] if len(cap_candidates) > 1 else None,
                    "current_xi": current_xi,
                    "current_bench": current_bench,
                    "changes_vs_current": {
                        "move_into_xi": [p["name"] for p in best_xi if p["name"] not in cur_xi_set],
                        "move_to_bench": [p["name"] for p in players if p["is_starter"] and p["name"] not in rec_xi_set],
                    },
                }
            )
            return result

def evaluate_transfers(transfer_rows: list[dict[str, Any]], free_transfers: int | None) -> dict[str, Any]:
    """Bewertet legale 1-for-1-Transfers anhand von Free Transfers und Horizon Gain."""
    parsed: list[dict[str, Any]] = []
    issues: list[str] = []

    for raw in transfer_rows:
        nr = _row_norm(raw)
        out_name = _get(nr, "out_name")
        in_name = _get(nr, "in_name")
        if not out_name or not in_name:
            continue
        gain = _to_float(_get(nr, "horizon_index_gain"))
        rem_bank = _to_float(_get(nr, "remaining_bank_m"))
        if rem_bank is not None and rem_bank < -1e-6:
            issues.append(f"{out_name} -> {in_name} hat negative Restbank ({rem_bank:.1f}m).")

        if free_transfers is None:
            hit_label = "unbekannt (Free Transfers pruefen)"
            hit_points = None
        elif free_transfers >= 1:
            hit_label = "Free Transfer (0 Pkt. Hit)"
            hit_points = 0
        else:
            hit_label = "-4 Pkt. Hit"
            hit_points = -4

        parsed.append(
            {
                "out_name": _get(nr, "out_name"),
                "out_team": _get(nr, "out_team"),
                "position": _get(nr, "position"),
                "out_selling_price_m": _to_float(_get(nr, "out_selling_price_m")),
                "out_selected_by_percent": _to_float(_get(nr, "out_selected_by_percent")),
                "out_horizon_index_3gw": _to_float(_get(nr, "out_horizon_index_3gw", "out_horizon_index_3gw")),
                "out_xpts_next_match": _to_float(_get(nr, "out_xpts_next_match")),
                "out_xpts_next_3gw": _to_float(_get(nr, "out_xpts_next_3gw")),
                "in_name": _get(nr, "in_name"),
                "in_team": _get(nr, "in_team"),
                "in_price_m": _to_float(_get(nr, "in_price_m")),
                "in_selected_by_percent": _to_float(_get(nr, "in_selected_by_percent")),
                "in_suspension_risk": _to_bool(_get(nr, "in_suspension_risk", default=False)),
                "in_yellow_cards": _to_float(_get(nr, "in_yellow_cards")),
                "in_red_cards": _to_float(_get(nr, "in_red_cards")),
                "in_next_1": _get(nr, "in_next_1"),
                "in_next_3": _get(nr, "in_next_3"),
                "in_horizon_index_3gw": _to_float(_get(nr, "in_horizon_index_3gw", "in_horizon_index_3gw")),
                "in_transfer_index": _to_float(_get(nr, "in_transfer_index")),
                "horizon_index_gain": _to_float(_get(nr, "horizon_index_gain", "horizon_index_gain")),
                "in_xpts_next_match": _to_float(_get(nr, "in_xpts_next_match")),
                "in_xpts_next_3gw": _to_float(_get(nr, "in_xpts_next_3gw")),
                "in_xpts_next_3gw_adj": _to_float(_get(nr, "in_xpts_next_3gw_adj")),
                "xpts_gain_3gw": _to_float(_get(nr, "xpts_gain_3gw")),
                "remaining_bank_m": _to_float(_get(nr, "remaining_bank_m")),
            }
        )

    parsed.sort(key=lambda t: t["horizon_index_gain"] if t["horizon_index_gain"] is not None else -999.0, reverse=True)
    if free_transfers is None:
            ft_note = "unknown (verify free transfers)"
    elif free_transfers >= 1:
        ft_note = f"{free_transfers} free transfer(s) AVAILABLE — first {free_transfers} move(s) cost 0 pts (NOT already used)"
    else:
        ft_note = "0 free transfers remaining — every move costs a -4 pt hit"

    return {
        "count": len(parsed),
        "free_transfers_available": free_transfers,
        "transfer_budget_note": ft_note,
        "top_recommendations": parsed[:5],
        "issues": issues,
        }


def validate_wildcard_squad(players: list[dict[str, Any]], budget: float = 100.0) -> dict[str, Any]:
    """Prueft 15-Spieler-Kader auf 2/5/5/3-Split, <= £100.0m und max. 3 pro Verein."""
    counts = {"GKP": 0, "DEF": 0, "MID": 0, "FWD": 0}
    clubs: dict[str, int] = {}
    total_cost = 0.0
    issues: list[str] = []

    for raw in players:
        nr = _row_norm(raw)
        pos = _norm_pos(_get(nr, "position"))
        team = str(_get(nr, "team_short", "team", default="")).strip().upper()
        price = _to_float(_get(nr, "current_price", "in_price_m", "price")) or 0.0
        if pos in counts:
            counts[pos] += 1
        if team:
            clubs[team] = clubs.get(team, 0) + 1
        total_cost += price

    if len(players) != 15:
        issues.append(f"Kader hat {len(players)} Spieler statt 15.")
    expected = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
    if counts != expected:
        issues.append(f"Positionsverteilung {counts} entspricht nicht {expected}.")
    if total_cost > budget + 1e-6:
        issues.append(f"Gesamtkosten £{total_cost:.1f}m ueber Budget £{budget:.1f}m.")
    for club, cnt in clubs.items():
        if cnt > 3:
            issues.append(f"Mehr als 3 Spieler vom Verein {club} ({cnt}).")

    return {
        "ok": not issues,
        "total_cost_m": round(total_cost, 1),
        "remaining_bank_m": round(budget - total_cost, 1),
        "position_counts": counts,
        "club_counts": clubs,
        "issues": issues,
    }


def run_deterministic_checks(
    intent: str,
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """Fuehrt alle passenden deterministischen Checks auf den Genie-Result-Sets aus."""
    data_warnings: list[str] = []
    optimal_xi: dict[str, Any] | None = None
    transfer_summary: dict[str, Any] | None = None
    badges: list[str] = []

    for idx, item in enumerate(evidence, start=1):
        if item.get("error"):
            data_warnings.append(f"Q{idx} fehlgeschlagen: {item['error']}")
            continue
        rows = item.get("rows") or []
        if item.get("truncated"):
            data_warnings.append(
                f"Q{idx} abgeschnitten: {item.get('total_rows', len(rows))} Zeilen gefunden, nur {len(rows)} verwendet."
            )
        if not rows:
            data_warnings.append(f"Q{idx} lieferte 0 Zeilen (evtl. leere Tabelle oder zu enger Filter).")
            continue

        kind = detect_evidence_kind(rows)
        if kind == "my_squad" and optimal_xi is None:
            optimal_xi = optimize_starting_xi(rows)
        elif kind == "transfers" and transfer_summary is None:
            ft = optimal_xi.get("free_transfers") if optimal_xi else None
            transfer_summary = evaluate_transfers(rows, ft)

    # Falls Transfer-Query vor Squad-Query lief, Free Transfers nachtragen
    if transfer_summary and optimal_xi and transfer_summary.get("free_transfers_available") is None:
        ft = optimal_xi.get("free_transfers")
        if ft is not None:
            transfer_summary = evaluate_transfers(
                next((it["rows"] for it in evidence if detect_evidence_kind(it.get("rows") or []) == "transfers"), []),
                ft,
            )

    if optimal_xi:
        if optimal_xi.get("ok"):
            badges.append(f"✓ {optimal_xi['player_count']} Kader-Spieler")
        else:
            badges.append(f"⚠ Kader-Check: {optimal_xi['player_count']} Spieler")
        if optimal_xi.get("formation"):
            badges.append(f"✓ Formation {optimal_xi['formation']}")
        data_warnings.extend(optimal_xi.get("issues") or [])

    if transfer_summary:
        badges.append(f"✓ {transfer_summary['count']} Transfer-Optionen geprueft")
        data_warnings.extend(transfer_summary.get("issues") or [])

    if intent == "wildcard":
        data_warnings.append(
            "Hinweis: Wildcard-Kombination wird im Text zusammengestellt — pruefe 2/5/5/3, <= £100.0m und max. 3/Klub anhand der Evidence-Rows."
        )

    return {
        "intent": intent,
        "optimal_xi": optimal_xi,
        "transfer_summary": transfer_summary,
        "data_warnings": data_warnings,
        "badges": badges,
    }


def _collect_known_numbers(obj: Any, bucket: set[float]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_known_numbers(v, bucket)
    elif isinstance(obj, list):
        for v in obj:
            _collect_known_numbers(v, bucket)
    else:
        num = _to_float(obj)
        if num is not None:
            bucket.add(round(num, 2))


def verify_briefing_numbers(
    report: str,
    evidence: list[dict[str, Any]],
    computed_checks: dict[str, Any],
    user_prompt: str = "",
) -> list[str]:
    """Leichter Post-Check: vergleicht £-Preise, Kapitaen und Tabellenspieler gegen Genie-Rows."""
    warnings: list[str] = []
    known_nums: set[float] = {0.0, 100.0}
    for item in evidence:
        _collect_known_numbers(item.get("rows") or [], known_nums)
    _collect_known_numbers(computed_checks, known_nums)
    for m in re.findall(r"\d+(?:\.\d+)?", user_prompt):
        val = _to_float(m)
        if val is not None:
            known_nums.add(round(val, 2))

    # 1. Preisangaben (£X.Ym) abgleichen
    checked_prices: set[float] = set()
    for raw_price in re.findall(r"£\s*(\d+(?:\.\d+)?)\s*m\b", report, flags=re.IGNORECASE):
        price = round(float(raw_price), 2)
        if price in checked_prices:
            continue
        checked_prices.add(price)
        if not any(abs(price - ref) <= 0.05 for ref in known_nums):
            warnings.append(
                f"Preis £{price:.1f}m nicht direkt als Einzelwert in den Genie-Rows gefunden (evtl. Summe/Rundung pruefen)."
            )

    # 2. Deterministische Kapitaens- & Vize-Vorgabe abgleichen
    optimal_xi = computed_checks.get("optimal_xi") or {}
    report_low = report.lower()
    cap = optimal_xi.get("captain")
    vc = optimal_xi.get("vice_captain")
    if cap and cap.lower() not in report_low:
        warnings.append(f"Berechneter Kapitaen '{cap}' erscheint nicht im Briefing.")
    if vc and vc.lower() not in report_low:
        warnings.append(f"Berechneter Vizekapitaen '{vc}' erscheint nicht im Briefing.")

    # 3. Fettgedruckte Spielernamen in Positions-Tabellenzeilen gegen Evidence abgleichen
    known_players: set[str] = set()
    for item in evidence:
        for row in item.get("rows") or []:
            nr = _row_norm(row)
            for key in ("player_name", "out_name", "in_name"):
                val = nr.get(key)
                if val:
                    known_players.add(str(val).strip().lower())

    if known_players:
        pos_row_re = re.compile(r"\|\s*\*{0,2}(?:GKP|DEF|MID|FWD)\*{0,2}\s*\|\s*\*\*([^*|]+)\*\*")
        for match in pos_row_re.finditer(report):
            candidate = re.sub(r"\((?:C|VC|c|vc)\)", "", match.group(1)).strip().lower()
            if candidate and not any(candidate in kp or kp in candidate for kp in known_players):
                warnings.append(f"Tabellen-Spieler '{match.group(1).strip()}' nicht in den Genie-Rows gefunden.")

    return warnings
