package engineering.carr.hanzianimator.data

import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class PackedStrokeOrderProviderTest {
    @Test fun aFailedReadReachesEveryCallerAndIsRetried() = runTest {
        var reads = 0
        val provider = PackedStrokeOrderProvider({ key -> assertEquals("strokes.hzp", key); reads++; error("offline") }, backgroundScope)
        val results = List(8) { async { runCatching { provider.strokeOrder("我") } } }.awaitAll()
        assertEquals(8, results.count { it.exceptionOrNull()?.message == "offline" })
        val before = reads
        assertFailsWith<IllegalStateException> { provider.strokeOrder("我") }
        assertEquals(before + 1, reads)
    }

    @Test fun textWithoutACharacterNeverTouchesTheSource() = runTest {
        val provider = PackedStrokeOrderProvider({ error("must not read") }, backgroundScope)
        assertEquals(null, provider.strokeOrder(""))
        assertEquals(null, provider.strokeOrder("\uDC00"))
    }
}
