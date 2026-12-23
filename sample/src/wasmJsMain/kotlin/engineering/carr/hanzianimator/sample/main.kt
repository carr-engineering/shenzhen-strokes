package engineering.carr.hanzianimator.sample

import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.window.ComposeViewport

@OptIn(ExperimentalComposeUiApi::class)
fun main() {
    val embed = embedRequest()
    ComposeViewport {
        if (embed != null) Embed(embed) else SampleApp()
    }
}
