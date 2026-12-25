package com.example.fpl_android_app.fpl

/**
 * Typisierte Datenmodelle fuer den Kader-Tab. Alle Werte stammen aus der
 * query_sql-Bridge (JSON-Strings/Zahlen) und werden defensiv geparst
 * (toDoubleOrNull/toIntOrNull) - null bedeutet "Wert fehlt/nicht numerisch",
 * niemals 0 als Ersatzwert.
 */

/** Eine Zeile aus `fpl_analytics.03_gold.my_squad_metrics` (Is Current Squad = true). */
data class SquadPlayer(
    val slot: Int?,
    val isStarter: Boolean,
    val isCaptain: Boolean,
    val isViceCaptain: Boolean,
    val playerName: String?,
    val position: String?,
    val team: String?,
    val status: String?,
    val suspensionRisk: Boolean,
    val next1Opponent: String?,
    val next3Opponents: String?,
    val xptsNextMatch: Double?,
    val xptsNext3gw: Double?,
    val purchasePriceM: Double?,
    val sellingPriceM: Double?,
    val currentPriceM: Double?,
    val pPlay: Double?,
    val form: Double?,
    val next3AvgFdr: Double?,
    val horizonIndex3gw: Double?,
    /** Metadaten (Bank/Team Value/Free Transfers/Chips) stehen in jeder Zeile - aus Zeile 1. */
    val bankM: Double?,
    val teamValueM: Double?,
    val freeTransfers: Int?,
    val availableChips: String?,
)

/** Aggregiertes Squad-Ergebnis: 15 Spieler + die Manager-Metadaten aus Zeile 1. */
data class SquadData(
    val players: List<SquadPlayer>,
    val bankM: Double?,
    val teamValueM: Double?,
    val freeTransfers: Int?,
    /** app.py: free_transfers NULL -> Anzeige "Unlimited". */
    val freeTransfersUnlimited: Boolean,
    val availableChips: String?,
)

/** Eine Zeile aus `fpl_analytics.03_gold.fact_manager_gameweek`. */
data class GwHistoryRow(
    val gameweekId: Int?,
    val gwPoints: Double?,
    val netGwPoints: Double?,
    val averageEntryScore: Double?,
    val pointsVsAverage: Double?,
    val pointsOnBench: Double?,
    val eventTransfersCost: Double?,
    val overallRank: Long?,
)

/** Gesamter Kader-Tab-Cache: Squad + GW-Historie + Ladezeitpunkt. */
data class KaderData(
    val squad: SquadData,
    val gwHistory: List<GwHistoryRow>,
    val loadedAtMillis: Long,
)

/**
 * Eine Zeile aus `fpl_analytics.03_gold.gold_transfer_recommendations`
 * (Analyse-Unteransicht "Transfer Planner", Spalten exakt wie in 05_agent/app.py).
 */
data class TransferRecommendation(
    val outName: String?,
    val outTeam: String?,
    val position: String?,
    val outSellingPriceM: Double?,
    val outStatus: String?,
    val outSuspensionRisk: Boolean?,
    val outHorizonIndex3gw: Double?,
    val outXptsNextMatch: Double?,
    val outXptsNext3gw: Double?,
    val outNext3: String?,
    val inName: String?,
    val inTeam: String?,
    val inPriceM: Double?,
    val inForm: Double?,
    val inSuspensionRisk: Boolean?,
    val inYellowCards: Double?,
    val inNext1: String?,
    val inNext3: String?,
    val inNext3Fdr: Double?,
    val inHorizonIndex3gw: Double?,
    val inTransferIndex: Double?,
    val horizonIndexGain: Double?,
    val inXptsNextMatch: Double?,
    val inXptsNext3gw: Double?,
    val inXptsNext3gwAdj: Double?,
    val xptsGain3gw: Double?,
    val remainingBankM: Double?,
)

/**
 * Eine aggregierte Zeile aus `fpl_analytics.03_gold.fpl_metrics`
 * (Analyse-Unteransicht "Global Player Scouting", Spalten exakt wie in
 * query_fpl_metrics in 05_agent/app.py).
 */
data class ScoutPlayer(
    val playerName: String?,
    val position: String?,
    val team: String?,
    val priceM: Double?,
    val status: String?,
    val suspensionRisk: Boolean,
    val next3Opponents: String?,
    val pPlay: Double?,
    val form: Double?,
    val horizonIndex3gw: Double?,
    val horizonValueIndex: Double?,
    val next3AvgFdr: Double?,
    val r4XgiPer90: Double?,
    val defContribPer90: Double?,
    val goalsPrevented: Double?,
    val totalPoints: Double?,
    val appearances: Double?,
    val totalMinutes: Double?,
    val goals: Double?,
    val totalXg: Double?,
    val totalXa: Double?,
    val totalXgi: Double?,
    val xgOverperf: Double?,
    val ptsPerMatch: Double?,
    val ptsPer90: Double?,
    val ptsPerMillion: Double?,
)
