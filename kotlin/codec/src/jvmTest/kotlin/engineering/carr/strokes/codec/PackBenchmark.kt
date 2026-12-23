package engineering.carr.strokes.codec

import java.io.File
import java.util.zip.GZIPInputStream

/**
 * Times one format in a fresh process; strokes/tools/strokepack/bench.sh runs it on this machine and on a phone.
 * Arguments: "old" or "new", the file, and the characters to draw.
 */
object PackBenchmark {
    @JvmStatic fun main(args: Array<String>) {
        val (kind, path, text) = args
        val chars = ArrayList<String>()
        var i = 0
        while (i < text.length) { val n = Character.charCount(text.codePointAt(i)); chars += text.substring(i, i + n); i += n }
        fun open(): (String) -> Any? = if (kind == "new") {
            val pack = StrokePack(File(path).readBytes()); { c -> pack.strokeOrder(c) }
        } else {
            val archive = BinaryStrokeArchive(GZIPInputStream(File(path).inputStream().buffered(65536), 65536).use { it.readBytes() }); { c -> archive.strokeOrder(c) }
        }
        val a = System.nanoTime()
        val read = open()
        val b = System.nanoTime()
        checkNotNull(read(chars[0]))
        val c = System.nanoTime()
        val each = LongArray(chars.size - 1) { val t = System.nanoTime(); checkNotNull(read(chars[it + 1])) { chars[it + 1] }; System.nanoTime() - t }
        val runtime = Runtime.getRuntime()
        repeat(3) { System.gc(); Thread.sleep(30) }
        val kept = (runtime.totalMemory() - runtime.freeMemory()) / 1e6
        val warm = LongArray(9) { val t = System.nanoTime(); open(); System.nanoTime() - t }.sorted()[4]
        val sorted = each.sorted()
        val late = each.toList().takeLast(each.size / 4).sorted()
        println("RESULT %.1f %.2f %.3f %.3f %.3f %.1f %.1f".format((b - a) / 1e6, (c - b) / 1e6, sorted[sorted.size / 2] / 1e6, sorted[sorted.size * 95 / 100] / 1e6, late[late.size / 2] / 1e6, kept, warm / 1e6))
        checkNotNull(read(chars[0]))
    }
}
