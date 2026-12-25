package com.example.fpl_android_app.fpl

import org.json.JSONArray
import org.json.JSONObject

/**
 * Exakte SQL-Statements aus 05_agent/app.py (Tab "My Squad Audit") - bewusst
 * 1:1 uebernommen (Tabellen, Views, Spalten und Aliase unverändert), ausgefuehrt
 * ueber die query_sql-Bridge (mobile_entry.query_sql -> Databricks Statement API).
 *
 * Die Queries sind statisch (keine Parametrisierung noetig): app.py filtert das
 * Squad ausschliesslich ueber `Is Current Squad = true` in der View selbst.
 */
object FplQueries {

    /** Tab 1 "My Squad Audit": Squad + Manager-Metadaten. */
    internal val SQUAD_SQL: String = """
        SELECT
          `Squad Slot` AS slot,
          `Is Starter` AS is_starter,
          `Is Captain` AS is_captain,
          `Is Vice Captain` AS is_vice_captain,
          `Player Name` AS player_name,
          `Position` AS position,
          `Team Short` AS team,
          `Status` AS status,
          `Suspension Risk` AS suspension_risk,
          `Next 1 Opponent` AS next_1_opponent,
          `Next 3 Opponents` AS next_3_opponents,
          ROUND(MEASURE(`xPts Next Match`), 2) AS xpts_next_match,
          ROUND(MEASURE(`xPts Next 3GW`), 2) AS xpts_next_3gw,
          ROUND(MEASURE(`Purchase Price`), 1) AS purchase_price_m,
          ROUND(MEASURE(`Selling Price`), 1) AS selling_price_m,
          ROUND(MEASURE(`Current Price`), 1) AS current_price_m,
          ROUND(MEASURE(`Selection Probability`), 2) AS p_play,
          ROUND(MEASURE(`Current Form`), 2) AS form,
          ROUND(MEASURE(`Next 3 Avg FDR`), 2) AS next_3_avg_fdr,
          ROUND(MEASURE(`Horizon Index 3GW`), 1) AS horizon_index_3gw,
          ROUND(MEASURE(`Bank`), 1) AS bank_m,
          ROUND(MEASURE(`Team Value`), 1) AS team_value_m,
          MEASURE(`Free Transfers`) AS free_transfers,
          `Available Chips` AS available_chips
        FROM fpl_analytics.03_gold.my_squad_metrics
        WHERE `Is Current Squad` = true
        GROUP BY ALL
        ORDER BY `Squad Slot` ASC
    """.trimIndent()

    /** Tab 1 "My Squad Audit": Manager-GW-Performance-Historie. */
    internal val GW_HISTORY_SQL: String = """
        SELECT
          gameweek_id, gw_points, net_gw_points, average_entry_score,
          points_vs_average, points_on_bench, event_transfers_cost, overall_rank
        FROM fpl_analytics.03_gold.fact_manager_gameweek
        ORDER BY gameweek_id ASC
    """.trimIndent()

    /**
     * Tab 2 "Transfer Planner": gold_transfer_recommendations - SQL 1:1 aus
     * 05_agent/app.py (inkl. Sortierung horizon_index_gain DESC, xpts_gain_3gw DESC).
     */
    internal val TRANSFER_RECOMMENDATIONS_SQL: String = """
        SELECT
          out_name, out_team, position, out_selling_price_m, out_status,
          out_suspension_risk, out_horizon_index_3gw,
          out_xpts_next_match, out_xpts_next_3gw, out_next_3,
          in_name, in_team, in_price_m, in_form,
          in_suspension_risk, in_yellow_cards, in_next_1, in_next_3, in_next_3_fdr,
          in_horizon_index_3gw, in_transfer_index, horizon_index_gain,
          in_xpts_next_match, in_xpts_next_3gw, in_xpts_next_3gw_adj,
          xpts_gain_3gw, remaining_bank_m
        FROM fpl_analytics.03_gold.gold_transfer_recommendations
        ORDER BY horizon_index_gain DESC, xpts_gain_3gw DESC
    """.trimIndent()

    /**
     * Tab 3 "Global Player Scouting": query_fpl_metrics aus 05_agent/app.py,
     * mit den Sidebar-Defaults instanziiert (gw 1-38, max_price 20.0, alle vier
     * Positionen). Spalten/Views unveraendert; die Position-/Preis-Filter sowie
     * min_minutes/min_p_play werden (wie app.py es fuer Minuten/Wahrscheinlichkeit
     * bereits tut) clientseitig auf den gecachten Zeilen angewendet, damit die
     * Filter ohne erneuten SQL-Call reagieren.
     */
    internal val SCOUT_METRICS_SQL: String = """
        SELECT
          `Player Name` AS player_name,
          `Position` AS position,
          `Team Short` AS team,
          `Current Price` AS price_m,
          `Status` AS status,
          `Suspension Risk` AS suspension_risk,
          `Next 3 Opponents` AS next_3_opponents,
          ROUND(MEASURE(`Selection Probability`), 2) AS p_play,
          ROUND(MEASURE(`Current Form`), 2) AS form,
          ROUND(MEASURE(`Horizon Index 3GW`), 2) AS horizon_index_3gw,
          ROUND(MEASURE(`Horizon Value Index`), 3) AS horizon_value_index,
          ROUND(MEASURE(`Next 3 Avg FDR`), 2) AS next_3_avg_fdr,
          ROUND(MEASURE(`Rolling 4GW xGI per 90`), 2) AS r4_xgi_per_90,
          ROUND(MEASURE(`Defensive Contributions per 90`), 2) AS def_contrib_per_90,
          ROUND(MEASURE(`Goals Prevented`), 2) AS goals_prevented,
          MEASURE(`Total Points`) AS total_points,
          MEASURE(`Appearances`) AS appearances,
          MEASURE(`Total Minutes`) AS total_minutes,
          MEASURE(`Goals`) AS goals,
          ROUND(MEASURE(`Total xG`), 2) AS total_xg,
          ROUND(MEASURE(`Total xA`), 2) AS total_xa,
          ROUND(MEASURE(`Total xGI`), 2) AS total_xgi,
          ROUND(MEASURE(`xG Overperformance`), 2) AS xg_overperf,
          ROUND(MEASURE(`Points per Match`), 2) AS pts_per_match,
          ROUND(MEASURE(`Points per 90`), 2) AS pts_per_90,
          ROUND(MEASURE(`Points per Million`), 2) AS pts_per_million
        FROM fpl_analytics.03_gold.fpl_metrics
        WHERE `Gameweek` BETWEEN 1 AND 38
          AND `Current Price` <= 20.0
          AND `Position` IN ('GKP', 'DEF', 'MID', 'FWD')
        GROUP BY ALL
        ORDER BY horizon_index_3gw DESC
    """.trimIndent()
}

/**
 * Defensives Parsing der query_sql-Antwort in die typisierten Datenmodelle.
 * Erwartetes Format (statement_rows in shared/databricks_rest.py):
 * {"columns": [..], "rows": [[..], ..], "row_count": int, "truncated": bool, "state": str}
 *
 * Spalten werden ueber den Namen indiziert (Reihenfolge aus dem Manifest),
 * Zellen koennen JSON-Zahlen, Strings oder null sein.
 */
object FplQueryParser {

    fun parseSquad(result: JSONObject): SquadData {
        val cols = columnIndex(result)
        val rows = dataRows(result)
        val players = rows.map { row -> parseSquadPlayer(row, cols) }
        val meta = players.firstOrNull()
        return SquadData(
            players = players,
            bankM = meta?.bankM,
            teamValueM = meta?.teamValueM,
            freeTransfers = meta?.freeTransfers,
            freeTransfersUnlimited = meta == null || meta.freeTransfers == null,
            availableChips = meta?.availableChips,
        )
    }

    fun parseGwHistory(result: JSONObject): List<GwHistoryRow> {
        val cols = columnIndex(result)
        return dataRows(result).map { row ->
            GwHistoryRow(
                gameweekId = cellInt(row, cols["gameweek_id"]),
                gwPoints = cellDouble(row, cols["gw_points"]),
                netGwPoints = cellDouble(row, cols["net_gw_points"]),
                averageEntryScore = cellDouble(row, cols["average_entry_score"]),
                pointsVsAverage = cellDouble(row, cols["points_vs_average"]),
                pointsOnBench = cellDouble(row, cols["points_on_bench"]),
                eventTransfersCost = cellDouble(row, cols["event_transfers_cost"]),
                overallRank = cellLong(row, cols["overall_rank"]),
            )
        }
    }

    fun parseTransfers(result: JSONObject): List<TransferRecommendation> {
        val cols = columnIndex(result)
        return dataRows(result).map { row ->
            TransferRecommendation(
                outName = cellString(row, cols["out_name"]),
                outTeam = cellString(row, cols["out_team"]),
                position = cellString(row, cols["position"]),
                outSellingPriceM = cellDouble(row, cols["out_selling_price_m"]),
                outStatus = cellString(row, cols["out_status"]),
                outSuspensionRisk = cellBool(row, cols["out_suspension_risk"]),
                outHorizonIndex3gw = cellDouble(row, cols["out_horizon_index_3gw"]),
                outXptsNextMatch = cellDouble(row, cols["out_xpts_next_match"]),
                outXptsNext3gw = cellDouble(row, cols["out_xpts_next_3gw"]),
                outNext3 = cellString(row, cols["out_next_3"]),
                inName = cellString(row, cols["in_name"]),
                inTeam = cellString(row, cols["in_team"]),
                inPriceM = cellDouble(row, cols["in_price_m"]),
                inForm = cellDouble(row, cols["in_form"]),
                inSuspensionRisk = cellBool(row, cols["in_suspension_risk"]),
                inYellowCards = cellDouble(row, cols["in_yellow_cards"]),
                inNext1 = cellString(row, cols["in_next_1"]),
                inNext3 = cellString(row, cols["in_next_3"]),
                inNext3Fdr = cellDouble(row, cols["in_next_3_fdr"]),
                inHorizonIndex3gw = cellDouble(row, cols["in_horizon_index_3gw"]),
                inTransferIndex = cellDouble(row, cols["in_transfer_index"]),
                horizonIndexGain = cellDouble(row, cols["horizon_index_gain"]),
                inXptsNextMatch = cellDouble(row, cols["in_xpts_next_match"]),
                inXptsNext3gw = cellDouble(row, cols["in_xpts_next_3gw"]),
                inXptsNext3gwAdj = cellDouble(row, cols["in_xpts_next_3gw_adj"]),
                xptsGain3gw = cellDouble(row, cols["xpts_gain_3gw"]),
                remainingBankM = cellDouble(row, cols["remaining_bank_m"]),
            )
        }
    }

    fun parseScoutPlayers(result: JSONObject): List<ScoutPlayer> {
        val cols = columnIndex(result)
        return dataRows(result).map { row ->
            ScoutPlayer(
                playerName = cellString(row, cols["player_name"]),
                position = cellString(row, cols["position"]),
                team = cellString(row, cols["team"]),
                priceM = cellDouble(row, cols["price_m"]),
                status = cellString(row, cols["status"]),
                suspensionRisk = cellBool(row, cols["suspension_risk"]) ?: false,
                next3Opponents = cellString(row, cols["next_3_opponents"]),
                pPlay = cellDouble(row, cols["p_play"]),
                form = cellDouble(row, cols["form"]),
                horizonIndex3gw = cellDouble(row, cols["horizon_index_3gw"]),
                horizonValueIndex = cellDouble(row, cols["horizon_value_index"]),
                next3AvgFdr = cellDouble(row, cols["next_3_avg_fdr"]),
                r4XgiPer90 = cellDouble(row, cols["r4_xgi_per_90"]),
                defContribPer90 = cellDouble(row, cols["def_contrib_per_90"]),
                goalsPrevented = cellDouble(row, cols["goals_prevented"]),
                totalPoints = cellDouble(row, cols["total_points"]),
                appearances = cellDouble(row, cols["appearances"]),
                totalMinutes = cellDouble(row, cols["total_minutes"]),
                goals = cellDouble(row, cols["goals"]),
                totalXg = cellDouble(row, cols["total_xg"]),
                totalXa = cellDouble(row, cols["total_xa"]),
                totalXgi = cellDouble(row, cols["total_xgi"]),
                xgOverperf = cellDouble(row, cols["xg_overperf"]),
                ptsPerMatch = cellDouble(row, cols["pts_per_match"]),
                ptsPer90 = cellDouble(row, cols["pts_per_90"]),
                ptsPerMillion = cellDouble(row, cols["pts_per_million"]),
            )
        }
    }

    // ------------------------------------------------------------ internals

    private fun parseSquadPlayer(row: JSONArray, cols: Map<String, Int>): SquadPlayer = SquadPlayer(
        slot = cellInt(row, cols["slot"]),
        isStarter = cellBool(row, cols["is_starter"]) ?: false,
        isCaptain = cellBool(row, cols["is_captain"]) ?: false,
        isViceCaptain = cellBool(row, cols["is_vice_captain"]) ?: false,
        playerName = cellString(row, cols["player_name"]),
        position = cellString(row, cols["position"]),
        team = cellString(row, cols["team"]),
        status = cellString(row, cols["status"]),
        suspensionRisk = cellBool(row, cols["suspension_risk"]) ?: false,
        next1Opponent = cellString(row, cols["next_1_opponent"]),
        next3Opponents = cellString(row, cols["next_3_opponents"]),
        xptsNextMatch = cellDouble(row, cols["xpts_next_match"]),
        xptsNext3gw = cellDouble(row, cols["xpts_next_3gw"]),
        purchasePriceM = cellDouble(row, cols["purchase_price_m"]),
        sellingPriceM = cellDouble(row, cols["selling_price_m"]),
        currentPriceM = cellDouble(row, cols["current_price_m"]),
        pPlay = cellDouble(row, cols["p_play"]),
        form = cellDouble(row, cols["form"]),
        next3AvgFdr = cellDouble(row, cols["next_3_avg_fdr"]),
        horizonIndex3gw = cellDouble(row, cols["horizon_index_3gw"]),
        bankM = cellDouble(row, cols["bank_m"]),
        teamValueM = cellDouble(row, cols["team_value_m"]),
        freeTransfers = cellInt(row, cols["free_transfers"]),
        availableChips = cellString(row, cols["available_chips"]),
    )

    private fun columnIndex(result: JSONObject): Map<String, Int> {
        val cols = result.optJSONArray("columns") ?: JSONArray()
        val map = HashMap<String, Int>(cols.length())
        for (i in 0 until cols.length()) {
            val name = cols.optString(i)
            if (name.isNotEmpty()) map[name] = i
        }
        return map
    }

    private fun dataRows(result: JSONObject): List<JSONArray> {
        val rows = result.optJSONArray("rows") ?: return emptyList()
        return (0 until rows.length()).mapNotNull { rows.optJSONArray(it) }
    }

    private fun cellValue(row: JSONArray, index: Int?): Any? {
        if (index == null || index < 0 || index >= row.length()) return null
        val value = row.opt(index)
        return if (value == null || value == JSONObject.NULL) null else value
    }

    private fun cellString(row: JSONArray, index: Int?): String? {
        val value = cellValue(row, index) ?: return null
        return value.toString().trim().ifEmpty { null }
    }

    private fun cellDouble(row: JSONArray, index: Int?): Double? =
        cellString(row, index)?.toDoubleOrNull()

    private fun cellInt(row: JSONArray, index: Int?): Int? =
        // String-Zahlen wie "3.0" (gerundete Measures) trotzdem zulassen.
        cellDouble(row, index)?.toInt()

    private fun cellLong(row: JSONArray, index: Int?): Long? =
        cellDouble(row, index)?.toLong()

    private fun cellBool(row: JSONArray, index: Int?): Boolean? {
        val value = cellValue(row, index)
        if (value is Boolean) return value
        return when (cellString(row, index)?.lowercase()) {
            "true", "1", "t", "yes" -> true
            "false", "0", "f", "no" -> false
            else -> null
        }
    }
}
