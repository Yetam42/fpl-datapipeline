package com.example.fpl_android_app.fpl

import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView

private const val FPL_URL = "https://fantasy.premierleague.com/my-team"
private const val TAG = "FplAuth"

// Token-Capture-Hook (X-API-Authorization) + JS-Bridge liegen gemeinsam in
// FplAuthHook.kt und werden auch vom Manager-Tab-WebView genutzt.

@Composable
fun FplLoginWebViewScreen(
    onTokenCaptured: (String) -> Unit,
    onCookieStatus: (Boolean) -> Unit,
    onClose: () -> Unit,
) {
    var tokenCaptured by remember { mutableStateOf(false) }
    var lastCapturedToken by remember { mutableStateOf<String?>(null) }
    var cookieCaptured by remember { mutableStateOf(false) }
    val mainHandler = remember { Handler(Looper.getMainLooper()) }

    fun reportToken(raw: String) {
        val value = raw.trim()
        if (value.isEmpty()) return
        mainHandler.post {
            if (value != lastCapturedToken) {
                lastCapturedToken = value
                tokenCaptured = true
                onTokenCaptured(value)
            }
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(
                    text = if (tokenCaptured) "Token erfasst" else "Token: noch nicht erfasst",
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (tokenCaptured) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = if (cookieCaptured) "Cookies erfasst" else "Cookies: noch keine",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Button(onClick = {
                CookieManager.getInstance().flush()
                val cookieHeader = CookieManager.getInstance().getCookie("https://fantasy.premierleague.com/")
                onCookieStatus(!cookieHeader.isNullOrEmpty())
                onClose()
            }) {
                Text("Fertig")
            }
        }

        AndroidView(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f),
            factory = { context ->
                val isDebuggable = (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0
                if (isDebuggable) {
                    WebView.setWebContentsDebuggingEnabled(true)
                }

                WebView(context).apply {
                    settings.javaScriptEnabled = true
                    settings.domStorageEnabled = true
                    CookieManager.getInstance().setAcceptCookie(true)
                    CookieManager.getInstance().setAcceptThirdPartyCookies(this, true)

                    addJavascriptInterface(
                        FplAuthJsBridge(
                            onApiAuth = { reportToken(it) },
                            onDiagnostic = { if (isDebuggable) Log.d(TAG, it) },
                        ),
                        "FplAuthBridge",
                    )

                    webViewClient = object : WebViewClient() {
                        override fun shouldInterceptRequest(
                            view: WebView,
                            request: WebResourceRequest,
                        ): WebResourceResponse? {
                            val host = request.url.host.orEmpty()
                            if (host == "fantasy.premierleague.com") {
                                val headers = request.requestHeaders
                                extractApiAuthHeader(headers)?.let { hit ->
                                    if (isDebuggable) Log.d(TAG, "shouldInterceptRequest: x-api-authorization")
                                    reportToken(hit)
                                }
                            }
                            return null
                        }

                        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                            if (url.contains("fantasy.premierleague.com")) {
                                view.evaluateJavascript(FPL_AUTH_HOOK_JS, null)
                            }
                        }

                        override fun onPageFinished(view: WebView, url: String) {
                            if (url.contains("fantasy.premierleague.com")) {
                                view.evaluateJavascript(FPL_AUTH_HOOK_JS, null)
                                if (isDebuggable && !tokenCaptured) {
                                    view.evaluateJavascript(FPL_AUTH_STORAGE_DIAG_JS, null)
                                }
                            }
                            CookieManager.getInstance().flush()
                            val cookieHeader =
                                CookieManager.getInstance().getCookie("https://fantasy.premierleague.com/")
                            cookieCaptured = !cookieHeader.isNullOrEmpty()
                            onCookieStatus(cookieCaptured)
                        }
                    }

                    loadUrl(FPL_URL)
                }
            },
            onRelease = { webView -> webView.stopLoading() },
        )
    }
}
