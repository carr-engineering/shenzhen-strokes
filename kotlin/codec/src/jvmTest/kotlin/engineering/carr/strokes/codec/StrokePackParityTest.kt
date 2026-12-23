package engineering.carr.strokes.codec

import java.io.File
import java.util.zip.GZIPInputStream
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.float
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlin.math.abs
import kotlin.test.*

/** The Kotlin decoder against strokes/tools/strokepack/read.py: same grouping, and coordinates to a hundredth. */
class StrokePackParityTest {
    private val root = File(requireNotNull(System.getProperty("hanzi.repositoryRoot")))
    private val bytes = File(root, "strokes/strokes.hzp").readBytes()
    private val expected = File(System.getProperty("hanzi.packParity") ?: "$root/strokes/fixtures/strokepack-parity.json.gz")

    @Test fun readsWhatTheReferenceDecoderReads() {
        val pack = StrokePack(bytes)
        val rows = Json.parseToJsonElement(GZIPInputStream(expected.inputStream()).bufferedReader().readText()).jsonObject
        assertTrue(rows.size >= 50)
        var worst = 0f
        for ((character, row) in rows) {
            val want = row.jsonObject
            fun ints(key: String) = want.getValue(key).jsonArray.map { it.jsonPrimitive.int }
            val got = assertNotNull(pack.read(character), character)
            assertEquals(want.getValue("op").jsonPrimitive.content, got.operator.orEmpty(), character)
            assertEquals(want.getValue("parts").jsonArray.map { it.jsonPrimitive.content }, got.order.components, character)
            assertEquals(ints("owner"), got.order.strokes.map { it.componentIndex }, character)
            assertEquals(ints("radical"), got.order.strokes.map { if (it.isRadical) 1 else 0 }, character)
            assertEquals(ints("child"), got.childOfStroke, character)
            assertEquals(want.getValue("children").jsonArray.map { c -> c.jsonArray.map { it.jsonPrimitive.content } }, got.children.map { listOf(it.operator.orEmpty(), it.label) }, character)
            assertEquals(want.getValue("tree"), row(assertNotNull(pack.parts(character), character)), character)
            val strokes = want.getValue("strokes").jsonArray
            assertEquals(strokes.size, got.order.strokeCount, character)
            strokes.forEachIndexed { i, s ->
                val stroke = got.order.strokes[i]
                worst = maxOf(worst, apart(s.jsonArray[0].jsonArray, stroke.outline.copyCoordinates(), "$character $i outline"))
                worst = maxOf(worst, apart(s.jsonArray[1].jsonArray, stroke.median.flatMap { listOf(it.x, it.y) }.toFloatArray(), "$character $i median"))
            }
        }
        println("${rows.size} characters, largest difference $worst")
    }

    private fun row(part: CharacterPart): JsonArray = JsonArray(listOf(
        JsonPrimitive(part.label), JsonPrimitive(part.operator), JsonArray(part.strokes.map { JsonPrimitive(it) }), JsonArray(part.children.map(::row)),
    ))

    @Test fun takesEveryCharacterApartAsThePartsTableDoes() {
        val pack = StrokePack(bytes)
        val table = File(root, "strokes/tools/partgen/structure.tsv").readLines().drop(1).associate { it.substringBefore('\t') to it.substringAfter('\t') }
        for (c in pack.characters()) {
            val part = assertNotNull(pack.parts(c), c)
            assertEquals(table[c], if (part.children.isEmpty()) "" else part.operator + part.children.joinToString("") { it.label }, c)
        }
    }

    private fun apart(want: JsonArray, got: FloatArray, where: String): Float {
        assertEquals(want.size, got.size, where)
        val most = got.indices.maxOf { abs(got[it] - want[it].jsonPrimitive.float) }
        assertTrue(most < 0.02f, "$where differs by $most")
        return most
    }

    @Test fun listsAndDrawsEveryCharacter() {
        val pack = StrokePack(bytes)
        val all = pack.characters()
        assertEquals(pack.characterCount, all.size)
        assertEquals(all.size, all.toSet().size)
        for (c in all) assertTrue(assertNotNull(pack.strokeOrder(c), c).supportsPractice, "$c cannot be practised")
    }

    @Test fun missingCharactersAndDamageAreReported() {
        val pack = StrokePack(bytes)
        for (c in listOf("", "a", "\u0000", "一二", "\uD800", "\uDBFF\uDFFF")) { assertNull(pack.read(c)); assertNull(pack.parts(c)) }
        for (at in listOf(0, 10, 5000, bytes.size / 2, bytes.size - 1)) {
            assertFailsWith<IllegalArgumentException> { StrokePack(bytes.copyOf().also { it[at] = (it[at].toInt() xor 1).toByte() }) }
        }
        assertFailsWith<IllegalArgumentException> { StrokePack(bytes.copyOf(bytes.size - 9)) }
    }

    @Test fun aHostileFileWithAValidChecksumIsRefusedOrDrawnWithinLimits() {
        val random = kotlin.random.Random(7)
        var refused = 0
        var drawn = 0
        repeat(300) { round ->
            val bad = bytes.copyOf()
            val where = listOf(20314, 70000, bytes.size - 4)[round % 3]
            repeat(1 + random.nextInt(6)) { bad[4 + random.nextInt(where - 4)] = random.nextInt(256).toByte() }
            val crc = java.util.zip.CRC32().apply { update(bad, 0, bad.size - 4) }.value.toInt()
            for (i in 0..3) bad[bad.size - 4 + i] = (crc shr (24 - 8 * i)).toByte()
            val pack = try { StrokePack(bad) } catch (e: RuntimeException) { refused++; return@repeat }
            for (c in listOf("永", "龘", "的", "我")) try {
                pack.parts(c)
                pack.read(c)?.let { assertTrue(it.order.strokeCount <= 255); drawn++ }
            } catch (e: IllegalArgumentException) { refused++ }
        }
        assertTrue(refused > 50 && drawn > 50, "$refused refused, $drawn drawn")
    }
}
