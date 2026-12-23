package engineering.carr.hanzianimator.sample

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import engineering.carr.hanzianimator.compose.HanziStrokePractice
import engineering.carr.hanzianimator.data.BundledStrokeOrderProvider
import engineering.carr.hanzianimator.data.browserBundledDataSource
import kotlinx.browser.window
import org.w3c.dom.events.Event

/** What the address asks for: `#c=永&mode=play` or `mode=quiz`. */
internal data class EmbedRequest(val character: String, val quiz: Boolean)

@OptIn(kotlin.js.ExperimentalWasmJsInterop::class)
private fun decode(text: String): String = js("decodeURIComponent(text)")

internal fun embedRequest(): EmbedRequest? {
    val values = window.location.hash.removePrefix("#").split('&').associate { it.substringBefore('=') to it.substringAfter('=', "") }
    return values["c"]?.let { EmbedRequest(decode(it), values["mode"] == "quiz") }
}

/** One character that plays or takes strokes, for the demo site. */
@Composable
internal fun Embed(first: EmbedRequest) {
    val scope = rememberCoroutineScope()
    val provider = remember { BundledStrokeOrderProvider(scope, browserBundledDataSource("../../strokes/")) }
    var request by remember { mutableStateOf(first) }
    DisposableEffect(Unit) {
        val listener: (Event) -> Unit = { embedRequest()?.let { request = it } }
        window.addEventListener("hashchange", listener)
        onDispose { window.removeEventListener("hashchange", listener) }
    }
    HanziStrokePractice(
        character = request.character,
        provider = provider,
        modifier = Modifier.fillMaxSize(),
        controls = { controller ->
            LaunchedEffect(controller, request) { if (request.quiz) controller.startQuiz() else controller.play() }
        },
    )
}
