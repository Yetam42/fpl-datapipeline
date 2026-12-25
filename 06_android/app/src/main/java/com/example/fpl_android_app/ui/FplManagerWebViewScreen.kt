package com.example.fpl_android_app.ui

import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.View
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.CookieManager
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.example.fpl_android_app.fpl.FplAppController
import com.example.fpl_android_app.fpl.FplAuthJsBridge
import com.example.fpl_android_app.fpl.FPL_AUTH_HOOK_JS
import com.example.fpl_android_app.fpl.FPL_AUTH_STORAGE_DIAG_JS
import com.example.fpl_android_app.fpl.extractApiAuthHeader

private const val MANAGER_URL = "https://fantasy.premierleague.com/my-team"
private const val TAG = "FplManager"
private const val CONSOLE_TAG = "FplManagerWebView"
private const val CONSOLE_LOG_MAX = 300

/**
 * UI-Zustand des Manager-WebViews (Navigation + Ladestatus). Bewusst ausserhalb
 * der WebView-Instanz gehalten, damit die Buttons auf Compose-States reagieren.
 */
class FplManagerState {
    var canGoBack by mutableStateOf(false)
    var canGoForward by mutableStateOf(false)
    var isLoading by mutableStateOf(false)
}

/**
 * Erstellt die Manager-WebView genau einmal. Die Instanz wird in der Root-
 * Composable via `remember` gehalten und ueber Tab-Wechsel hinweg am Leben
 * erhalten (nur attach/detach), damit offene Seiten (z. B. Transfers) nicht
 * neu geladen werden.
 *
 * Teilt Session/Cookies mit FplLoginWebViewScreen ueber denselben globalen
 * CookieManager und installiert denselben Token-Capture-Hook
 * (X-API-Authorization) - Token/Cookie-Status im Controller bleiben aktuell.
 */
fun createFplManagerWebView(
    context: Context,
    state: FplManagerState,
    app: FplAppController,
): WebView {
    // settings.databaseEnabled ist in neueren WebView-APIs deprecated, wird aber
    // fuer FPL-Session-Storage-Kompatibilitaet explizit gesetzt.
    @Suppress("DEPRECATION")
    fun configureLegacySettings(settings: android.webkit.WebSettings) {
        settings.databaseEnabled = true
    }

    val isDebuggable = (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0
    if (isDebuggable) {
        WebView.setWebContentsDebuggingEnabled(true)
    }
    val mainHandler = Handler(Looper.getMainLooper())

    return WebView(context).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        configureLegacySettings(settings)
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        // Popups/Dialoge der FPL-Seite: window.open im selben WebView ausfuehren.
        // setSupportMultipleWindows bleibt bewusst false, solange onCreateWindow
        // nicht vollstaendig implementiert ist (sonst verpuffen neue Fenster lautlos).
        settings.javaScriptCanOpenWindowsAutomatically = true
        settings.setSupportMultipleWindows(false)
        // Kein User-Agent-Override: FPL bekommt den nativen Mobile-WebView-UA.
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(this, true)
        // Hardware-Layer garantieren: SOFTWARE-Layer bricht position:fixed/<dialog>.
        setLayerType(View.LAYER_TYPE_NONE, null)

        addJavascriptInterface(
            FplAuthJsBridge(
                onApiAuth = { token -> mainHandler.post { app.onTokenCaptured(token) } },
                onDiagnostic = { if (isDebuggable) Log.d(TAG, it) },
            ),
            "FplAuthBridge",
        )

        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(
                view: WebView,
                request: WebResourceRequest,
            ): Boolean {
                val url = request.url
                val scheme = url.scheme?.lowercase()
                if (scheme == "http" || scheme == "https") {
                    // Normale Navigation (inkl. Premier-League-SSO-Redirects) im WebView halten.
                    return false
                }
                // Nicht-HTTP-Schemes (mailto, intent, ...) an das System weitergeben.
                return try {
                    view.context.startActivity(Intent(Intent.ACTION_VIEW, url))
                    true
                } catch (e: Exception) {
                    if (isDebuggable) Log.d(TAG, "no handler for $scheme")
                    true
                }
            }

            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest,
            ): WebResourceResponse? {
                val host = request.url.host.orEmpty()
                if (host == "fantasy.premierleague.com") {
                    extractApiAuthHeader(request.requestHeaders)?.let { hit ->
                        if (isDebuggable) Log.d(TAG, "shouldInterceptRequest: x-api-authorization")
                        mainHandler.post { app.onTokenCaptured(hit) }
                    }
                }
                return null
            }

            override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                state.isLoading = true
                if (url.contains("fantasy.premierleague.com")) {
                    view.evaluateJavascript(FPL_AUTH_HOOK_JS, null)
                }
            }

            override fun onPageFinished(view: WebView, url: String) {
                if (url.contains("fantasy.premierleague.com")) {
                    view.evaluateJavascript(FPL_AUTH_HOOK_JS, null)
                }
                CookieManager.getInstance().flush()
                val cookieHeader =
                    CookieManager.getInstance().getCookie("https://fantasy.premierleague.com/")
                app.onCookieStatus(!cookieHeader.isNullOrEmpty())
                state.isLoading = false
                state.canGoBack = view.canGoBack()
                state.canGoForward = view.canGoForward()
            }
        }

        // Ladestatus + vollstaendiger JS-Dialog-/Popup-Support: alert/confirm/prompt
        // werden explizit als AlertDialog bedient, damit sie nie lautlos verpuffen.
        webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView, newProgress: Int) {
                state.isLoading = newProgress < 100
            }

            override fun onJsAlert(
                view: WebView,
                url: String,
                message: String,
                result: JsResult,
            ): Boolean {
                showJsAlertDialog(view, message, result)
                return true
            }

            override fun onJsConfirm(
                view: WebView,
                url: String,
                message: String,
                result: JsResult,
            ): Boolean {
                showJsConfirmDialog(view, message, result)
                return true
            }

            override fun onJsPrompt(
                view: WebView,
                url: String,
                message: String,
                defaultValue: String,
                result: JsPromptResult,
            ): Boolean {
                showJsPromptDialog(view, message, defaultValue, result)
                return true
            }

            override fun onConsoleMessage(consoleMessage: ConsoleMessage): Boolean {
                val level = consoleMessage.messageLevel()
                // Nur WARN/ERROR, gekuerzt - niemals Tokens/Cookies/Auth-Header loggen.
                if (isDebuggable &&
                    (level == ConsoleMessage.MessageLevel.ERROR ||
                            level == ConsoleMessage.MessageLevel.WARNING)
                ) {
                    val text =
                        "${consoleMessage.sourceId()}:${consoleMessage.lineNumber()} " +
                                consoleMessage.message()
                    if (level == ConsoleMessage.MessageLevel.ERROR) {
                        Log.e(CONSOLE_TAG, text.take(CONSOLE_LOG_MAX))
                    } else {
                        Log.w(CONSOLE_TAG, text.take(CONSOLE_LOG_MAX))
                    }
                }
                return true
            }
        }

        loadUrl(MANAGER_URL)
    }
}

/**
 * Manager-Tab: voll nutzbare Fantasy-Premier-League-WebView mit schlanker
 * Steuerleiste (Zurueck/Vor/Reload/Home) und LinearProgressIndicator.
 */
@Composable
fun FplManagerTab(
    app: FplAppController,
    webView: WebView,
    state: FplManagerState,
    modifier: Modifier = Modifier,
) {
    // Back geht zuerst im WebView zurueck, solange es Historie gibt.
    BackHandler(enabled = state.canGoBack) {
        webView.goBack()
    }

    Column(modifier = modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            BrowserButton("◀", enabled = state.canGoBack, onClick = { webView.goBack() })
            BrowserButton("▶", enabled = state.canGoForward, onClick = { webView.goForward() })
            BrowserButton("⟳", enabled = true, onClick = { webView.reload() })
            BrowserButton("⌂", enabled = true, onClick = { webView.loadUrl(MANAGER_URL) })
            Text(
                text = "fantasy.premierleague.com",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 4.dp),
            )
        }
        if (state.isLoading) {
            LinearProgressIndicator(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 8.dp),
            )
        }
        AndroidView(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f),
            factory = {
                // Volle Touch- und Overlay-Flaeche: WebView explizit MATCH_PARENT
                // (nicht in einem verticalScroll-Container - waere ein Clipping-Risiko).
                webView.layoutParams = ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT,
                )
                webView
            },
            onRelease = { view ->
                CookieManager.getInstance().flush()
                view.stopLoading()
            },
        )
    }
}

@Composable
private fun BrowserButton(
    symbol: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp),
        modifier = Modifier.size(40.dp),
    ) {
        Text(symbol)
    }
}

/**
 * JS-Dialoge (alert/confirm/prompt) als Android-AlertDialog bedienen, damit sie
 * im WebView nie lautlos verpuffen. JsResult immer genau einmal konsumieren:
 * Buttons setzen das Ergebnis direkt, OnCancel (Back/ausserhalb) faengt es ab.
 */
private fun showJsAlertDialog(view: WebView, message: String, result: JsResult) {
    try {
        android.app.AlertDialog.Builder(view.context)
            .setTitle("FPL")
            .setMessage(message)
            .setPositiveButton(android.R.string.ok, null)
            .setOnDismissListener { result.confirm() }
            .show()
    } catch (e: Exception) {
        result.cancel()
    }
}

private fun showJsConfirmDialog(view: WebView, message: String, result: JsResult) {
    try {
        android.app.AlertDialog.Builder(view.context)
            .setTitle("FPL")
            .setMessage(message)
            .setPositiveButton(android.R.string.ok) { d, _ ->
                result.confirm()
                d.dismiss()
            }
            .setNegativeButton(android.R.string.cancel) { d, _ ->
                result.cancel()
                d.dismiss()
            }
            .setOnCancelListener { result.cancel() }
            .show()
    } catch (e: Exception) {
        result.cancel()
    }
}

private fun showJsPromptDialog(
    view: WebView,
    message: String,
    defaultValue: String,
    result: JsPromptResult,
) {
    try {
        val input = EditText(view.context)
        input.setText(defaultValue)
        input.setSelection(input.text.length)
        android.app.AlertDialog.Builder(view.context)
            .setTitle("FPL")
            .setMessage(message)
            .setView(input)
            .setPositiveButton(android.R.string.ok) { d, _ ->
                result.confirm(input.text.toString())
                d.dismiss()
            }
            .setNegativeButton(android.R.string.cancel) { d, _ ->
                result.cancel()
                d.dismiss()
            }
            .setOnCancelListener { result.cancel() }
            .show()
    } catch (e: Exception) {
        result.cancel()
    }
}
