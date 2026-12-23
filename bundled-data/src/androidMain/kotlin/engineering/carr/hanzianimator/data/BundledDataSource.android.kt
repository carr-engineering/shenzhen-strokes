package engineering.carr.hanzianimator.data

import android.content.res.AssetManager
import java.io.ByteArrayOutputStream
import java.io.InputStream

/** Reads the stroke file packaged in the application's assets. */
public fun androidBundledDataSource(assets: AssetManager, basePath: String = "strokes"): StrokeDataSource =
    StrokeDataSource { key ->
        require(!key.contains("..") && !key.startsWith('/')) { "Invalid asset key" }
        assets.open("${basePath.trimEnd('/')}/$key").use(::readBounded)
    }

public actual fun platformBundledDataSource(): StrokeDataSource = StrokeDataSource {
    error("Android requires androidBundledDataSource(context.assets) supplied to BundledStrokeOrderProvider")
}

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
