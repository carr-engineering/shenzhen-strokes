package engineering.carr.hanzianimator.data

import java.io.ByteArrayOutputStream
import java.io.InputStream

/** Reads the packaged stroke file through a caller-selected class loader. */
public fun jvmBundledDataSource(
    classLoader: ClassLoader = BundledStrokeOrderProvider::class.java.classLoader,
    basePath: String = "strokes",
): StrokeDataSource = StrokeDataSource { key ->
    require(!key.contains("..") && !key.startsWith('/')) { "Invalid resource key" }
    val stream = classLoader.getResourceAsStream("${basePath.trimEnd('/')}/$key")
        ?: error("Bundled stroke resource missing: $key")
    stream.use(::readBounded)
}

public actual fun platformBundledDataSource(): StrokeDataSource = jvmBundledDataSource()

private fun readBounded(input: InputStream): ByteArray {
    val output = ByteArrayOutputStream()
    val buffer = ByteArray(32768)
    while (true) {
        val count = input.read(buffer)
        if (count < 0) break
        require(output.size() <= 64 * 1024 * 1024 - count) { "Stroke resource exceeds 64 MiB" }
        output.write(buffer, 0, count)
    }
    return output.toByteArray()
}
