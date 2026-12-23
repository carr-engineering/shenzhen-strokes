@file:OptIn(kotlinx.cinterop.ExperimentalForeignApi::class)

package engineering.carr.hanzianimator.data

import kotlinx.cinterop.addressOf
import kotlinx.cinterop.usePinned
import platform.Foundation.NSBundle
import platform.Foundation.NSFileManager
import platform.posix.memcpy

/** Reads the stroke file from [basePath] in [bundle]; copy iosMain/resources/strokes there when embedding the framework. */
public fun iosBundledDataSource(bundle: NSBundle = NSBundle.mainBundle, basePath: String = "strokes"): StrokeDataSource =
    StrokeDataSource { key -> readBundleBytes(bundle, basePath, key) }

private fun readBundleBytes(bundle: NSBundle, basePath: String, key: String): ByteArray {
    require(!key.contains("..") && !key.startsWith('/')) { "Invalid bundle resource key" }
    val root = bundle.resourcePath ?: error("Bundle has no resource directory")
    val data = NSFileManager.defaultManager.contentsAtPath("$root/${basePath.trimEnd('/')}/$key")
        ?: error("Bundled stroke resource missing: $key")
    require(data.length <= (64 * 1024 * 1024).toULong()) { "Stroke resource exceeds 64 MiB" }
    val result = ByteArray(data.length.toInt())
    if (result.isNotEmpty()) result.usePinned { memcpy(it.addressOf(0), data.bytes, data.length) }
    return result
}

public actual fun platformBundledDataSource(): StrokeDataSource = iosBundledDataSource()
