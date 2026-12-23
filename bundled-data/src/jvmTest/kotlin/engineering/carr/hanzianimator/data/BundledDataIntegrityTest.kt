package engineering.carr.hanzianimator.data

import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class BundledDataIntegrityTest {
    /** strokes.json travels with the data, so new drawings need no change here. */
    private fun expectedCount() = javaClass.classLoader.getResourceAsStream("strokes/manifest.json")!!.bufferedReader().readText()
        .let { Regex("\"characters\": (\\d+)").find(it)!!.groupValues[1].toInt() }

    @Test
    fun indexContainsTheFullDataset() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        val characters = provider.availableCharacters()
        assertEquals(expectedCount(), characters.size)
        assertEquals(characters.size, characters.toSet().size, "characters should be unique")
    }

    @Test
    fun everyBundledCharacterParses() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        val characters = provider.availableCharacters()

        var parsed = 0
        for (character in characters) {
            val order = provider.strokeOrder(character)
            assertNotNull(order, "no stroke order for $character")
            assertTrue(order.strokeCount > 0, "empty stroke order for $character")
            val components = assertNotNull(order.components, "missing component metadata for $character")
            assertTrue(order.strokes.all { it.componentIndex == null || it.componentIndex in components.indices })
            assertEquals(components.indices.toSet(), order.strokes.mapNotNull { it.componentIndex }.toSet())
            assertTrue(order.strokes.none { it.componentIndex == null }, "a stroke of $character has no part")
            parsed++
        }
        assertEquals(expectedCount(), parsed)
    }

    @Test
    fun repeatedAndSplitPartsKeepTheirStrokes() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        val grove = assertNotNull(provider.character("林"))
        assertEquals(listOf("木", "木"), grove.order.components)
        assertEquals(List(4) { 0 } + List(4) { 1 }, grove.order.strokes.map { it.componentIndex })
        assertEquals("⿰", grove.operator)
        // 囗 is written around 玉 and closed last.
        val country = assertNotNull(provider.strokeOrder("国"))
        assertEquals(country.strokes.first().componentIndex, country.strokes.last().componentIndex)
        assertEquals(2, country.strokes.map { it.componentIndex }.toSet().size)
    }

    @Test
    fun parsesKnownCharacterWithExpectedStrokeCount() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        // 中 is written with four strokes; its medians are present.
        val order = assertNotNull(provider.strokeOrder("中"))
        assertEquals("中", order.character)
        assertEquals(4, order.strokeCount)
        assertTrue(order.strokes.all { it.hasDrawableMedian })
    }

    @Test
    fun returnsNullForUnknownCharacter() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        assertEquals(null, provider.strokeOrder("Z"))
    }

    @Test
    fun randomCharacterIsAlwaysResolvable() = runTest {
        val provider = BundledStrokeOrderProvider(scope = this)
        repeat(20) {
            val character = assertNotNull(provider.randomCharacter())
            assertNotNull(provider.strokeOrder(character))
        }
    }
}
