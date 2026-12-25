package com.example.fpl_android_app.fpl

import android.content.Context
import android.webkit.CookieManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.fpl_android_app.ui.AppTab
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Gemeinsamer App-Zustand des PoC: Navigation, Config, Logs, Busy-Guard und die
 * drei Python-Bridge-Aufrufe (Squad Refresh, SQL-Diagnose, Briefing).
 *
 * Bewusst eine normale Klasse mit Compose-States (kein ViewModel) - gehalten
 * via `remember` in der Root-Composable, damit der Zustand Tab-Wechsel ueberlebt.
 *
 * Wichtig: Der gemeinsame Busy-Guard verhindert ueberlappende Python-Aufrufe
 * (sonst wuerden sich die os.environ-Schreibzugriffe in mobile_entry.py in die
 * Quere kommen). Alle Aufrufe laufen auf Dispatchers.IO.
 */
class FplAppController(
    private val appContext: Context,
    private val scope: CoroutineScope,
) {

    // ------------------------------------------------------------- Navigation

    var selectedTab by mutableStateOf(AppTab.BRIEFING)
    var showWebView by mutableStateOf(false)
    var showLogsWindow by mutableStateOf(false)

    // ------------------------------------------------- Gemeinsamer Busy-Guard

    var isRunning by mutableStateOf(false)
        private set
    var activeTaskLabel by mutableStateOf<String?>(null)
        private set
    var lastRunOk by mutableStateOf<Boolean?>(null)
        private set

    // ------------------------------------------------------------------- Logs

    val logs = mutableStateListOf<String>()

    // ------------------------------------------------------------------ Config

    var configValues by mutableStateOf(FplConfigStore.load(appContext))
    var configSaved by mutableStateOf(false)

    // --------------------------------------------------------------- FPL Login

    var fplToken by mutableStateOf<String?>(null)
    var tokenCaptured by mutableStateOf(false)
    var cookiesCaptured by mutableStateOf(false)

    // ---------------------------------------------------------------- Briefing

    var briefingPrompt by mutableStateOf(BRIEFING_PROMPT_DEFAULT)
    var briefingReport by mutableStateOf<String?>(null)
    var briefingIntent by mutableStateOf<String?>(null)
    var briefingConversationId by mutableStateOf<String?>(null)
    var briefingHistory by mutableStateOf(listOf<String>())
    var briefingDataWarnings by mutableStateOf<List<String>>(emptyList())
    var briefingError by mutableStateOf<String?>(null)

    // ----------------------------------------------------------- SQL-Diagnose

    var sqlExpanded by mutableStateOf(false)
    var sqlQuery by mutableStateOf(SQL_QUERY_DEFAULT)
    var sqlResultText by mutableStateOf<String?>(null)

    // ----------------------------------------------------------- Squad Refresh

    var squadResultText by mutableStateOf<String?>(null)

    // ----------------------------------------------------------- Full Refresh

    var fullResultText by mutableStateOf<String?>(null)

    // ------------------------------------------------------------------ Kader

    /** Cache: geladene Squad- + GW-Historie-Daten (Tab-Wechsel loest keinen erneuten SQL-Call aus). */
    var kaderData by mutableStateOf<KaderData?>(null)
        private set
    var kaderError by mutableStateOf<String?>(null)
        private set
    var kaderLastUpdated by mutableStateOf<Long?>(null)
        private set

    /** Einmalige Auto-Load-Markierung, damit der Tab-Wechsel nur beim ersten Oeffnen laedt. */
    private var kaderAutoLoadAttempted = false

    // ---------------------------------------------------------------- Analyse

    /**
     * Analyse-Tab-Cache (getrennt pro Unteransicht, wie die getrennten SQL-Queries
     * in 05_agent/app.py). null = noch nicht geladen, leere Liste = geladen ohne Treffer.
     */
    var transferData by mutableStateOf<List<TransferRecommendation>?>(null)
        private set
    var transferError by mutableStateOf<String?>(null)
        private set
    var scoutData by mutableStateOf<List<ScoutPlayer>?>(null)
        private set
    var scoutError by mutableStateOf<String?>(null)
        private set
    var analyseLoadError by mutableStateOf<String?>(null)
        private set
    var analyseLastUpdated by mutableStateOf<Long?>(null)
        private set

    private var analyseAutoLoadAttempted = false

    // ------------------------------------------------------------------- Logs

    fun appendLog(line: String) {
        logs.add("[${timestamp()}] ${line ?: ""}")
    }

    fun clearLogs() {
        logs.clear()
    }

    fun logsAsText(): String = logs.joinToString(separator = "\n")

    private fun timestamp(): String =
        logTimeFormat.format(Date())

    // ------------------------------------------------------------------ Config

    fun pythonConfig(): Map<String, String> =
        configValues + ("FPL_SKILLS_DIR" to FplPython.skillsDir(appContext).absolutePath)

    fun saveConfig() {
        FplConfigStore.save(appContext, configValues)
        configSaved = true
        appendLog("Config gespeichert (Keystore-verschluesselt).")
    }

    fun clearConfig() {
        FplConfigStore.clear(appContext)
        configValues = emptyMap()
        configSaved = false
        appendLog("Config geloescht.")
    }

    // --------------------------------------------------------------- FPL Login

    fun onTokenCaptured(token: String?) {
        // Token selbst niemals loggen oder anzeigen - nur der Status.
        fplToken = token
        tokenCaptured = !token.isNullOrBlank()
    }

    fun onCookieStatus(captured: Boolean) {
        cookiesCaptured = captured
    }

    // ------------------------------------------------------------------- Tasks

    fun startSquadRefresh() {
        if (isRunning) return
        if (!tokenCaptured || !cookiesCaptured) {
            appendLog("Squad Refresh uebersprungen: Token/Cookies fehlen (erst FPL Login).")
            lastRunOk = false
            return
        }
        val token = fplToken.orEmpty()
        val cookie = cookieHeaderForFpl()
        val config = pythonConfig()
        beginTask(TASK_SQUAD_REFRESH)
        scope.launch(Dispatchers.IO) {
            appendLog("=== Squad Refresh (squad_only) gestartet ===")
            val result = FplPython.runSquadRefresh(appContext, token, cookie, config) { appendLog(it) }
            val summary = summarizeSquad(result)
            squadResultText = summary
            appendLog(summary)
            val ok = result.optBoolean("ok")
            appendLog("=== Squad Refresh beendet: ok=$ok ===")
            endTask(ok)
        }
    }

    fun startFullRefresh() {
        if (isRunning) return
        if (!tokenCaptured || !cookiesCaptured) {
            appendLog("Fetch all data uebersprungen: Token/Cookies fehlen (erst FPL Login).")
            lastRunOk = false
            return
        }
        val token = fplToken.orEmpty()
        val cookie = cookieHeaderForFpl()
        val config = pythonConfig()
        beginTask(TASK_FULL_REFRESH)
        scope.launch(Dispatchers.IO) {
            appendLog("=== Fetch all data (full) gestartet ===")
            appendLog("Hinweis: voller Bronze-Refresh inkl. Historie aller Spieler - dauert deutlich laenger.")
            val result = FplPython.runFullRefresh(appContext, token, cookie, config) { appendLog(it) }
            val summary = summarizeSquad(result)
            fullResultText = summary
            appendLog(summary)
            val ok = result.optBoolean("ok")
            appendLog("=== Fetch all data beendet: ok=$ok ===")
            endTask(ok)
        }
    }

    fun runSqlQuery() {
        if (isRunning) return
        val sql = sqlQuery
        if (sql.isBlank()) return
        val config = pythonConfig()
        beginTask(TASK_SQL_QUERY)
        scope.launch(Dispatchers.IO) {
            appendLog("=== SQL Query gestartet ===")
            appendLog("SQL: ${sql.replaceLineBreaks()}")
            val result = FplPython.querySql(appContext, sql, config) { appendLog(it) }
            val summary = summarizeSql(result)
            sqlResultText = summary
            appendLog(summary)
            val ok = result.optBoolean("ok")
            appendLog("=== SQL Query beendet: ok=$ok ===")
            endTask(ok)
        }
    }

    /**
     * Optionales einmaliges Auto-Laden beim ersten Oeffnen des Kader-Tabs -
     * nur wenn noch keine Daten im Cache liegen und die Config vollstaendig ist.
     */
    fun maybeAutoLoadKader() {
        if (kaderAutoLoadAttempted) return
        kaderAutoLoadAttempted = true
        if (kaderData == null && !isRunning) {
            loadKader(force = false)
        }
    }

    /**
     * Optionales einmaliges Auto-Laden beim ersten Oeffnen des Analyse-Tabs
     * (analog maybeAutoLoadKader).
     */
    fun maybeAutoLoadAnalyse() {
        if (analyseAutoLoadAttempted) return
        analyseAutoLoadAttempted = true
        if (transferData == null && scoutData == null && !isRunning) {
            loadAnalyse(force = false)
        }
    }

    /**
     * Laedt alle Kader-Queries sequenziell in EINER Coroutine auf Dispatchers.IO
     * unter dem gemeinsamen isRunning-Busy-Guard (keine parallelen Python-Aufrufe,
     * da mobile_entry.py os.environ global schreibt).
     *
     * force=false: nur laden, wenn der Cache noch leer ist (Tab-Wechsel ist kein Reload).
     * force=true : explizites Neuladen ueber den "Aktualisieren"-Button.
     */
    fun loadKader(force: Boolean) {
        if (isRunning) return
        if (!force && kaderData != null) return
        val config = pythonConfig()
        val missing = SQL_REQUIRED_CONFIG_KEYS.filter { config[it].isNullOrBlank() }
        if (missing.isNotEmpty()) {
            val message = "Fehlende Konfiguration: ${missing.joinToString(", ")} " +
                    "(bitte im Setup-Tab ausfuellen und speichern)"
            kaderError = message
            appendLog("Kader-Load uebersprungen: $message")
            return
        }
        beginTask(TASK_KADER)
        kaderError = null
        scope.launch(Dispatchers.IO) {
            appendLog("=== Kader-Load gestartet ===")
            appendLog("SQL 1/2: my_squad_metrics (Is Current Squad = true)")
            val squadResult = FplPython.querySql(appContext, FplQueries.SQUAD_SQL, config) { appendLog(it) }
            var squad: SquadData? = null
            var error: String? = null
            if (squadResult.optBoolean("ok")) {
                try {
                    squad = FplQueryParser.parseSquad(squadResult.optJSONObject("result") ?: JSONObject())
                } catch (e: Exception) {
                    error = "Parsing my_squad_metrics fehlgeschlagen: ${e.message}"
                    appendLog("Kotlin: $error")
                }
            } else {
                error = squadResult.optString("error").ifEmpty { "SQL-Fehler (my_squad_metrics)" }
            }

            var history: List<GwHistoryRow> = emptyList()
            if (squad != null) {
                appendLog("SQL 2/2: fact_manager_gameweek")
                val historyResult = FplPython.querySql(appContext, FplQueries.GW_HISTORY_SQL, config) { appendLog(it) }
                if (historyResult.optBoolean("ok")) {
                    try {
                        history = FplQueryParser.parseGwHistory(historyResult.optJSONObject("result") ?: JSONObject())
                    } catch (e: Exception) {
                        error = "Parsing fact_manager_gameweek fehlgeschlagen: ${e.message}"
                        appendLog("Kotlin: $error")
                    }
                } else {
                    error = historyResult.optString("error").ifEmpty { "SQL-Fehler (fact_manager_gameweek)" }
                }
            }

            val loadedSquad = squad
            val ok = loadedSquad != null && error == null
            if (loadedSquad != null && ok) {
                kaderData = KaderData(loadedSquad, history, System.currentTimeMillis())
                kaderError = null
                kaderLastUpdated = System.currentTimeMillis()
                appendLog("Kader-Load ok: ${loadedSquad.players.size} Spieler, ${history.size} GW-Zeile(n).")
            } else {
                kaderError = error ?: "Unbekannter Fehler beim Kader-Load"
                appendLog("Kader-Load fehlgeschlagen: $kaderError")
            }
            appendLog("=== Kader-Load beendet: ok=$ok ===")
            endTask(ok)
        }
    }

    /**
     * Laedt beide Analyse-Queries (Transfer Planner + Global Player Scouting)
     * sequenziell in EINER Coroutine auf Dispatchers.IO unter dem gemeinsamen
     * isRunning-Busy-Guard (analog loadKader - keine parallelen Python-Aufrufe,
     * da mobile_entry.py os.environ global schreibt).
     *
     * Fehler werden pro Unteransicht gemeldet; bereits gecachte Daten bleiben
     * bei einem Fehler erhalten.
     */
    fun loadAnalyse(force: Boolean) {
        if (isRunning) return
        if (!force && transferData != null && scoutData != null) return
        val config = pythonConfig()
        val missing = SQL_REQUIRED_CONFIG_KEYS.filter { config[it].isNullOrBlank() }
        if (missing.isNotEmpty()) {
            val message = "Fehlende Konfiguration: ${missing.joinToString(", ")} " +
                    "(bitte im Setup-Tab ausfuellen und speichern)"
            analyseLoadError = message
            appendLog("Analyse-Load uebersprungen: $message")
            return
        }
        beginTask(TASK_ANALYSE)
        transferError = null
        scoutError = null
        analyseLoadError = null
        scope.launch(Dispatchers.IO) {
            appendLog("=== Analyse-Load gestartet ===")

            appendLog("SQL 1/2: gold_transfer_recommendations")
            val transferResult =
                FplPython.querySql(appContext, FplQueries.TRANSFER_RECOMMENDATIONS_SQL, config) { appendLog(it) }
            var transfers: List<TransferRecommendation>? = null
            var transferFailure: String? = null
            if (transferResult.optBoolean("ok")) {
                try {
                    transfers = FplQueryParser.parseTransfers(transferResult.optJSONObject("result") ?: JSONObject())
                } catch (e: Exception) {
                    transferFailure = "Parsing gold_transfer_recommendations fehlgeschlagen: ${e.message}"
                    appendLog("Kotlin: $transferFailure")
                }
            } else {
                transferFailure =
                    transferResult.optString("error").ifEmpty { "SQL-Fehler (gold_transfer_recommendations)" }
            }
            if (transfers != null) transferData = transfers
            if (transferFailure != null) transferError = transferFailure

            appendLog("SQL 2/2: fpl_metrics (Scouting-Aggregat)")
            val scoutResult = FplPython.querySql(appContext, FplQueries.SCOUT_METRICS_SQL, config) { appendLog(it) }
            var scouts: List<ScoutPlayer>? = null
            var scoutFailure: String? = null
            if (scoutResult.optBoolean("ok")) {
                try {
                    scouts = FplQueryParser.parseScoutPlayers(scoutResult.optJSONObject("result") ?: JSONObject())
                } catch (e: Exception) {
                    scoutFailure = "Parsing fpl_metrics fehlgeschlagen: ${e.message}"
                    appendLog("Kotlin: $scoutFailure")
                }
            } else {
                scoutFailure = scoutResult.optString("error").ifEmpty { "SQL-Fehler (fpl_metrics)" }
            }
            if (scouts != null) scoutData = scouts
            if (scoutFailure != null) scoutError = scoutFailure

            val ok = transferFailure == null && scoutFailure == null
            if (ok) {
                analyseLastUpdated = System.currentTimeMillis()
                appendLog(
                    "Analyse-Load ok: ${transfers?.size ?: 0} Transfer-Empfehlung(en), " +
                            "${scouts?.size ?: 0} Scouting-Zeile(n)."
                )
            } else {
                appendLog("Analyse-Load unvollstaendig: transferError=$transferFailure, scoutError=$scoutFailure")
            }
            appendLog("=== Analyse-Load beendet: ok=$ok ===")
            endTask(ok)
        }
    }

    fun runBriefing() {
        if (isRunning) return
        val prompt = briefingPrompt
        if (prompt.isBlank()) return
        val history = briefingHistory
        val conversationId = briefingConversationId
        val config = pythonConfig()
        beginTask(TASK_BRIEFING)
        scope.launch(Dispatchers.IO) {
            appendLog("=== Briefing gestartet ===")
            appendLog("Prompt: $prompt")
            val result = FplPython.runBriefing(appContext, prompt, history, conversationId, config) { appendLog(it) }
            val summary = summarizeBriefing(result)
            appendLog(summary)
            val ok = result.optBoolean("ok")
            appendLog("=== Briefing beendet: ok=$ok ===")
            if (ok) {
                val inner = result.optJSONObject("result")
                briefingReport = inner?.optString("report")?.takeIf { it.isNotEmpty() } ?: ""
                briefingIntent = inner?.optString("intent")?.takeIf { it.isNotEmpty() }
                briefingConversationId = inner?.optString("conversation_id")?.takeIf { it.isNotEmpty() }
                briefingDataWarnings = inner?.optJSONArray("grounding_warnings")?.toStringList().orEmpty()
                briefingError = null
                briefingHistory = history + prompt
            } else {
                briefingError = result.optString("error").ifEmpty { "Unbekannter Fehler" }
                lastRunOk = false
            }
            endTask(ok)
        }
    }

    fun resetChat() {
        briefingConversationId = null
        briefingHistory = emptyList()
        briefingDataWarnings = emptyList()
        briefingError = null
        appendLog("Chat zurueckgesetzt (conversation_id + history geleert).")
    }

    // --------------------------------------------------------------- internals

    private fun beginTask(label: String) {
        isRunning = true
        activeTaskLabel = label
        lastRunOk = null
    }

    private fun endTask(ok: Boolean) {
        isRunning = false
        activeTaskLabel = null
        lastRunOk = ok
    }

    /** Liest die FPL-Cookies (gesamter Cookie-Header) aus dem persistenten CookieManager. */
    private fun cookieHeaderForFpl(): String =
        CookieManager.getInstance()
            .getCookie("https://fantasy.premierleague.com/")
            .orEmpty()

    companion object {
        const val TASK_SQUAD_REFRESH = "Squad Refresh (squad_only)"
        const val TASK_FULL_REFRESH = "Fetch all data (full)"
        const val TASK_SQL_QUERY = "SQL Query"
        const val TASK_BRIEFING = "Briefing"
        const val TASK_KADER = "Kader laden (query_sql)"
        const val TASK_ANALYSE = "Analyse laden (query_sql)"

        /** Pflicht-Config fuer query_sql (identisch zu _check_config in mobile_entry.py). */
        private val SQL_REQUIRED_CONFIG_KEYS = listOf(
            "DATABRICKS_HOST",
            "DATABRICKS_TOKEN",
            "DATABRICKS_WAREHOUSE_ID",
        )

        const val SQL_QUERY_DEFAULT = "SELECT 1 AS ok, current_timestamp() AS ts"
        const val BRIEFING_PROMPT_DEFAULT =
            "Gib mir einen kurzen Überblick über meinen aktuellen Kader und die nächste Deadline."

        private val logTimeFormat = SimpleDateFormat("HH:mm:ss", Locale.GERMANY)
    }
}

// ----------------------------------------------------------- Formatierungshelfer
// Kompakte, token-/cookie-freie Zusammenfassungen der Bridge-Ergebnisse.

private fun summarizeSquad(result: JSONObject): String {
    val ok = result.optBoolean("ok")
    return if (ok) {
        val inner = result.opt("result")
        (inner as? JSONObject)?.let { obj ->
            listOf("run_id", "run_page_url", "authenticated", "uploaded")
                .mapNotNull { key -> obj.opt(key)?.let { "$key=$it" } }
                .joinToString("\n")
                .ifEmpty { obj.toString().take(600) }
        } ?: result.optString("result").take(600).ifEmpty { "(leer)" }
    } else {
        "FEHLER: ${result.optString("error")}"
    }
}

private fun summarizeSql(result: JSONObject): String {
    if (!result.optBoolean("ok")) return "FEHLER: ${result.optString("error")}"
    val inner = result.optJSONObject("result")
        ?: return "ok (unerwartetes Ergebnisformat)"
    val columns = inner.optJSONArray("columns")?.let { cols ->
        (0 until cols.length()).map { cols.optString(it) }
    }.orEmpty()
    val rows = inner.optJSONArray("rows")
    val rowCount = inner.optInt("row_count", rows?.length() ?: 0)
    return buildString {
        append("ok: state=${inner.optString("state")}, ")
        append("$rowCount Zeile(n), ${columns.size} Spalte(n)")
        if (inner.optBoolean("truncated")) append(" (truncated)")
        if (columns.isNotEmpty()) append("\nSpalten: ${columns.joinToString(", ")}")
        rows?.let { data ->
            val preview = minOf(data.length(), 5)
            for (i in 0 until preview) {
                append("\n")
                append(data.optJSONArray(i)?.let { row ->
                    (0 until row.length()).joinToString(" | ") { cell -> row.optString(cell) }
                        ?: ""
                } ?: data.opt(i).toString())
            }
            if (data.length() > preview) append("\n... (${data.length() - preview} weitere)")
        }
    }
}

private fun summarizeBriefing(result: JSONObject): String {
    if (!result.optBoolean("ok")) return "FEHLER: ${result.optString("error")}"
    val inner = result.optJSONObject("result")
        ?: return "ok (unerwartetes Ergebnisformat)"
    return buildString {
        append("ok: intent=${inner.optString("intent")}")
        val convId = inner.optString("conversation_id")
        if (convId.isNotEmpty()) append(", conversation_id=$convId")
        append("\n--- report ---")
        append("\n${inner.optString("report").take(2000)}")
        val warnings = inner.optJSONArray("grounding_warnings")
        if (warnings != null && warnings.length() > 0) {
            append("\n--- grounding_warnings ---")
            for (i in 0 until warnings.length()) append("\n- ${warnings.opt(i)}")
        }
    }
}

private fun JSONArray.toStringList(): List<String> =
    (0 until length()).mapNotNull { i ->
        val value = opt(i)
        if (value == null || value == JSONObject.NULL) null else value.toString()
    }

private fun String.replaceLineBreaks(): String = replace("\n", " ").replace("\r", " ")
