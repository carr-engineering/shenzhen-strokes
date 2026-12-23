package engineering.carr.hanzianimator.codec

import engineering.carr.hanzianimator.core.*
import java.io.File
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream
import kotlin.math.abs
import kotlin.random.Random
import kotlin.test.*
import kotlinx.serialization.json.*

/**
 * Practice and playback cases that the JavaScript and Dart ports must answer as this library does.
 * They carry their own centre lines, so new drawings do not change them. After changing the rules here:
 * WRITE_SESSION_PARITY=1 ./gradlew :codec:jvmTest --tests '*SessionParity*'
 */
class SessionParityTest {
    private val root = File(requireNotNull(System.getProperty("hanzi.repositoryRoot")))
    private val file = File(root, "tools/fixtures/session-parity.json.gz")

    @Test fun answersAsRecorded() {
        if (System.getenv("WRITE_SESSION_PARITY") == "1") write()
        val rows = Json.parseToJsonElement(GZIPInputStream(file.inputStream()).bufferedReader().readText()).jsonArray
        var tries = 0
        for (row in rows) {
            val order = order(row.jsonObject.getValue("character").jsonPrimitive.content, row.jsonObject.getValue("medians").jsonArray.map(::points))
            for (t in row.jsonObject.getValue("tries").jsonArray.map { it.jsonObject }) {
                val got = recognize(order, t.getValue("stroke").jsonPrimitive.int, t.getValue("outline").jsonPrimitive.boolean, t.getValue("leniency").jsonPrimitive.float, points(t.getValue("trace")))
                assertEquals(t.getValue("status").jsonPrimitive.content, got.status.name, "${order.character} $t")
                tries++
            }
            for (f in row.jsonObject.getValue("frames").jsonArray.map { it.jsonArray }) {
                val got = frame(order, f[0].jsonPrimitive.long)
                f[1].jsonArray.forEachIndexed { i, p -> assertTrue(abs(p.jsonPrimitive.float - got[i]) < 0.001f) }
            }
        }
        assertTrue(rows.size >= 20 && tries >= 1000)
    }

    private fun points(json: JsonElement) = json.jsonArray.map { it.jsonPrimitive.float }.chunked(2).map { GlyphPoint(it[0], it[1]) }
    private fun order(character: String, medians: List<List<GlyphPoint>>) =
        StrokeOrder(character, medians.mapIndexed { i, m -> Stroke(i, StrokeOutline.EMPTY, m, false) })
    private fun recognize(order: StrokeOrder, stroke: Int, outline: Boolean, leniency: Float, trace: List<GlyphPoint>) =
        StrokeRecognizer.recognize(trace, order, stroke, outline, StrokeRecognitionConfig(leniency = leniency))
    private fun frame(order: StrokeOrder, at: Long) = StrokeAnimationPlanner.fromStrokeOrder(order).frameAt(at).progressByStroke

    private fun write() {
        val pack = StrokePack(File(root, "tools/fixtures/strokes.hzp").readBytes())
        val random = Random(20261223)
        fun JsonArrayBuilder.flat(points: List<GlyphPoint>) = points.forEach { add(it.x); add(it.y) }
        val rows = buildJsonArray {
            for (character in "一十永我你好水国的中森龍女心飞口乙凹那九".map(Char::toString)) addJsonObject {
                // Whole numbers: every language then starts from exactly the same input.
                fun whole(p: GlyphPoint) = GlyphPoint(kotlin.math.round(p.x), kotlin.math.round(p.y))
                val order = order(character, pack.read(character)!!.order.strokes.map { s -> s.median.map(::whole) })
                put("character", character)
                putJsonArray("medians") { order.strokes.forEach { s -> addJsonArray { flat(s.median) } } }
                putJsonArray("tries") {
                    val n = order.strokeCount
                    repeat(90) { k ->
                        val stroke = k % n
                        val from = order.strokes[if (k % 3 == 2) random.nextInt(n) else stroke].median.let { if (k % 11 == 5) it.reversed() else it }
                        val spread = listOf(0, 20, 60, 140, 260)[random.nextInt(5)]
                        val dx = random.nextInt(-spread, spread + 1); val dy = random.nextInt(-spread, spread + 1)
                        val size = listOf(1f, 1f, 1f, 0.7f, 0.3f, 1.6f)[random.nextInt(6)]
                        val jitter = listOf(0, 8, 30)[random.nextInt(3)]
                        val trace = from.map { whole(GlyphPoint((it.x - 512) * size + 512 + dx + random.nextInt(-jitter, jitter + 1), (it.y - 512) * size + 512 + dy + random.nextInt(-jitter, jitter + 1))) }
                            .let { if (k % 23 == 7) it.take(1) else it }
                        val outline = random.nextBoolean()
                        val leniency = listOf(1f, 1f, 0.5f, 1.5f)[random.nextInt(4)]
                        // A case on the edge of a rule would test rounding, not the port.
                        val got = recognize(order, stroke, outline, leniency, trace)
                        val firm = listOf(0.998f, 1.002f).all { recognize(order, stroke, outline, leniency * it, trace).status == got.status }
                        if (firm) addJsonObject {
                            put("stroke", stroke); put("outline", outline); put("leniency", leniency)
                            putJsonArray("trace") { flat(trace) }
                            put("status", got.status.name)
                        }
                    }
                }
                putJsonArray("frames") {
                    for (at in listOf(0L, 100L, 279L, 500L, 1234L, 2500L, 60000L)) addJsonArray { add(at); addJsonArray { frame(order, at).forEach { add(it) } } }
                }
            }
        }
        val counts = rows.flatMap { it.jsonObject.getValue("tries").jsonArray }.groupingBy { it.jsonObject.getValue("status").jsonPrimitive.content }.eachCount()
        println("session parity cases: $counts")
        GZIPOutputStream(file.outputStream()).bufferedWriter().use { it.write(rows.toString()) }
    }
}
