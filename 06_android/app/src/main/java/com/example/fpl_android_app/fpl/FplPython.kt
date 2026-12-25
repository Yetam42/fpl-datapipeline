package com.example.fpl_android_app.fpl

import android.content.Context
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.function.Consumer

/**
 * Duenne Bruecke zum mobilen Python-Core (mobile_entry.py).
 *
 * Python wird beim ersten Bedarf gestartet; alle Aufrufe muessen auf einem
 * Background-Dispatcher (z. B. Dispatchers.IO) erfolgen.
 */
object FplPython {

    private const val TAG = "FplPython"
    private const val ENTRY_MODULE = "mobile_entry"

    // Android-Asset-Pfad: build/generated/fpl_assets ist Assets-Root,
    // daher liegen die Skills direkt unter "skills/".
    private const val SKILLS_ASSET_DIR = "skills"

    @Volatile
    private var started = false

    private val startLock = Any()

    /** Startet die Python-Runtime genau einmal (idempotent). */
    fun start(context: Context) {
        if (started) return
        synchronized(startLock) {
            if (started) return
            Python.start(AndroidPlatform(context.applicationContext))
            started = true
            Log.i(TAG, "Python runtime started")
        }
    }

    /**
     * Entpackt die mitgelieferten Agent-Skills beim ersten Start nach filesDir/skills
     * und liefert den Pfad (wird spaeter als FPL_SKILLS_DIR an Python uebergeben).
     */
    fun skillsDir(context: Context): File {
        val dir = File(context.filesDir, "skills")
        if (dir.listFiles().isNullOrEmpty()) {
            dir.deleteRecursively()
            dir.mkdirs()
            copyAssetDir(context, SKILLS_ASSET_DIR, dir)
        }
        return dir
    }

    fun runSquadRefresh(
        context: Context,
        fplToken: String,
        fplCookie: String,
        config: Map<String, String>,
        onLog: (String) -> Unit,
    ): JSONObject = call(
        context,
        "run_squad_refresh",
        listOf(fplToken, fplCookie, configJson(config), logSink(onLog)),
        onLog,
    )

    fun runFullRefresh(
        context: Context,
        fplToken: String,
        fplCookie: String,
        config: Map<String, String>,
        onLog: (String) -> Unit,
    ): JSONObject = call(
        context,
        "run_full_refresh",
        listOf(fplToken, fplCookie, configJson(config), logSink(onLog)),
        onLog,
    )

    fun querySql(
        context: Context,
        sqlStatement: String,
        config: Map<String, String>,
        onLog: (String) -> Unit,
    ): JSONObject = call(
        context,
        "query_sql",
        listOf(sqlStatement, configJson(config)),
        onLog,
    )

    fun runBriefing(
        context: Context,
        prompt: String,
        history: List<String>,
        conversationId: String?,
        config: Map<String, String>,
        onLog: (String) -> Unit,
    ): JSONObject = call(
        context,
        "run_briefing_json",
        listOf(prompt, JSONArray(history).toString(), conversationId ?: "", configJson(config), logSink(onLog)),
        onLog,
    )

    // ------------------------------------------------------------- internals

    private fun call(context: Context, function: String, args: List<Any>, onLog: (String) -> Unit): JSONObject {
        start(context)
        return try {
            val entry = Python.getInstance().getModule(ENTRY_MODULE)
            JSONObject(entry.callAttr(function, *args.toTypedArray()).toString())
        } catch (e: Exception) {
            Log.e(TAG, "Python call $function failed", e)
            onLog("Kotlin: Python-Aufruf fehlgeschlagen: ${e.message}")
            JSONObject()
                .put("ok", false)
                .put("error", "${e.javaClass.simpleName}: ${e.message}")
                .put("result", JSONObject.NULL)
        }
    }

    private fun configJson(config: Map<String, String>): String = JSONObject(config).toString()

    private fun logSink(onLog: (String) -> Unit): Consumer<String> = Consumer { line ->
        onLog(line ?: "")
    }

    private fun copyAssetDir(context: Context, assetPath: String, targetDir: File) {
        val children = context.assets.list(assetPath) ?: return
        if (children.isEmpty()) {
            targetDir.parentFile?.mkdirs()
            context.assets.open(assetPath).use { input ->
                targetDir.outputStream().use { output -> input.copyTo(output) }
            }
            return
        }
        targetDir.mkdirs()
        for (name in children) {
            copyAssetDir(context, "$assetPath/$name", File(targetDir, name))
        }
    }
}
