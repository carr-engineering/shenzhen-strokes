import androidx.compose.runtime.Composable
import engineering.carr.strokes.compose.*
import engineering.carr.strokes.core.StrokeOrder
import engineering.carr.strokes.material3.*

@Composable
fun PublishedMaterialGlyph(order: StrokeOrder) {
    val controller = rememberStrokeOrderController(order)
    val style = MaterialStrokeOrderDefaults.style()
    StrokeOrderCanvas(controller, style = style)
    MaterialStrokeOrderControls(controller)
}
