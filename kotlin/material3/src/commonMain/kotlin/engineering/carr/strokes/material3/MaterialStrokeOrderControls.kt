package engineering.carr.strokes.material3

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import engineering.carr.strokes.compose.StrokeOrderController
import engineering.carr.strokes.compose.StrokeOrderControls
import engineering.carr.strokes.compose.StrokeOrderControlsLabels
import engineering.carr.strokes.compose.StrokeOrderLayoutConfig

/** Wrapping accessible controls using the application's current Material palette. */
@Composable
public fun MaterialStrokeOrderControls(
    controller: StrokeOrderController,
    modifier: Modifier = Modifier,
    layout: StrokeOrderLayoutConfig = StrokeOrderLayoutConfig(),
    labels: StrokeOrderControlsLabels = StrokeOrderControlsLabels()
): Unit = StrokeOrderControls(controller, modifier, layout, labels, MaterialStrokeOrderDefaults.style())
