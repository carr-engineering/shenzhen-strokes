package engineering.carr.strokes.sample

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import engineering.carr.strokes.data.BundledStrokeOrderProvider
import engineering.carr.strokes.sample.theme.InkTheme
import engineering.carr.strokes.sample.theme.ThemeMode
import engineering.carr.strokes.data.StrokeDataSource
import engineering.carr.strokes.data.platformBundledDataSource

/** Root of the sample: ink theme, bundled CJK font, and the animate/practice screen. */
@Composable
fun SampleApp(dataSource: StrokeDataSource? = null) {
    var themeMode by remember { mutableStateOf(ThemeMode.System) }
    val fontFamily = sampleFontFamily()
    val scope = rememberCoroutineScope()
    val source = remember(dataSource) { dataSource ?: platformBundledDataSource() }
    val provider = remember(scope, source) { BundledStrokeOrderProvider(scope = scope, source = source) }

    InkTheme(themeMode = themeMode, fontFamily = fontFamily) {
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(modifier = Modifier.fillMaxSize()) {
                TopBar(themeMode = themeMode, onCycleTheme = { themeMode = themeMode.next() })
                SampleScreen(provider = provider, modifier = Modifier.fillMaxSize())
            }
        }
    }
}

@Composable
private fun TopBar(themeMode: ThemeMode, onCycleTheme: () -> Unit) {
    BoxWithConstraints {
    val title = if (maxWidth < 480.dp) "Hanzi animator" else "shenzhen-strokes"
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.primary
            )
            Text(
                text = "Stroke-order animation & practice",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        TextButton(onClick = onCycleTheme) {
            Text("Theme: ${themeMode.label}")
        }
    }
}
}

private val ThemeMode.label: String
    get() = when (this) {
        ThemeMode.Light -> "Light"
        ThemeMode.Dark -> "Dark"
        ThemeMode.System -> "System"
    }

private fun ThemeMode.next(): ThemeMode = when (this) {
    ThemeMode.System -> ThemeMode.Light
    ThemeMode.Light -> ThemeMode.Dark
    ThemeMode.Dark -> ThemeMode.System
}
