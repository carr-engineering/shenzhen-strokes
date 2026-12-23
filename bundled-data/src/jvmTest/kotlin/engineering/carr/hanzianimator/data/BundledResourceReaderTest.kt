package engineering.carr.hanzianimator.data

import java.io.ByteArrayInputStream
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertFailsWith

class BundledResourceReaderTest {
    private fun source(bytes: ByteArray?): StrokeDataSource = jvmBundledDataSource(object : ClassLoader() {
        override fun getResourceAsStream(name: String) = bytes?.let(::ByteArrayInputStream)
    })

    @Test
    fun returnsTheFileAsItIs() = runTest {
        val bytes = ByteArray(100_000) { it.toByte() }
        assertContentEquals(bytes, source(bytes).read("strokes.hzp"))
    }

    @Test
    fun rejectsTraversalKeysAndReportsMissingOrDamagedFiles() = runTest {
        assertFailsWith<IllegalArgumentException> { source(byteArrayOf()).read("../elsewhere") }
        assertFailsWith<IllegalStateException> { source(null).read("strokes.hzp") }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            assertFailsWith<IllegalArgumentException> { BundledStrokeOrderProvider(scope, source(ByteArray(100))).strokeOrder("永") }
        } finally { scope.cancel() }
    }
}
