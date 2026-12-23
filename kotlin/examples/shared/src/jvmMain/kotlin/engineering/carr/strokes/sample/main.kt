package engineering.carr.strokes.sample

import androidx.compose.ui.window.Window
import androidx.compose.ui.window.application

fun main() = application {
    Window(
        onCloseRequest = ::exitApplication,
        title = "shenzhen-strokes sample",
    ) {
        SampleApp()
    }
}
