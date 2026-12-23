package engineering.carr.strokes.codec

import engineering.carr.strokes.core.GlyphPoint
import engineering.carr.strokes.core.OutlineCommand
import engineering.carr.strokes.core.Stroke
import engineering.carr.strokes.core.StrokeOrder
import engineering.carr.strokes.core.StrokeOutline
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.sqrt

/** One direct child of a character, such as 氵 in 江; [operator] is its own layout (⿰, ⿱ ...) or null for a single shape. */
public class StrokeChild(public val label: String, public val operator: String?)

/**
 * One part of a character, with the parts it is made of in turn. [label] is a character, or a layout such as `⿱𭕄凶`
 * for a group that is no character by itself, or `&…;` for the few parts Unicode lacks. [operator] says how [children]
 * are placed (⿰, ⿱ ...). [strokes] are indexes into the whole character's strokes; they are empty below a part that is
 * written with more or fewer strokes in this character than alone.
 */
public class CharacterPart(
    public val label: String,
    public val operator: String?,
    public val strokes: List<Int>,
    public val children: List<CharacterPart>,
)

/**
 * A decoded character. [order] groups its strokes by the smallest parts (down to radicals);
 * [childOfStroke] groups the same strokes by the direct [children]. [operator] is the top layout.
 */
public class PackedCharacter(
    public val order: StrokeOrder,
    public val operator: String?,
    public val children: List<StrokeChild>,
    public val childOfStroke: List<Int>,
)

/**
 * A stroke pack (HZP1): every character as a short recipe over shared part drawings.
 *
 * Keeps the packed bytes and builds one character per call, touching only the blocks it needs;
 * nothing is unpacked ahead of time. The format is described in strokes/tools/strokepack/FORMAT.md and
 * strokes/tools/strokepack/read.py is the reference decoder. Not safe for use by several threads at once:
 * PackedStrokeOrderProvider takes turns.
 */
public class StrokePack(bytes: ByteArray) {
    private val data = bytes.copyOf()
    private val count: Int
    private val perBlock: Int
    private val perPartBlock: Int
    private val clusterCount: Int
    private val groupOf: IntArray
    private val tables: Array<Table>
    private val partSize: IntArray
    private val partLabel: IntArray
    private val names: Array<String>
    private val firstOf: IntArray
    private val layouts = HashMap<String, String>()
    private val modelAt: IntArray
    private val partAt: IntArray
    private val blockAt: IntArray
    private val clusters: Array<Cluster?>

    public val packedByteSize: Int get() = data.size
    public val characterCount: Int get() = count

    init {
        require(data.size in 32..MAX_SIZE) { "Invalid pack length" }
        require(data[0].toInt() == 72 && data[1].toInt() == 90 && data[2].toInt() == 80 && data[3].toInt() == 49) { "Unsupported pack version" }
        val end = data.size - 4
        val stored = (0..3).fold(0) { a, i -> (a shl 8) or (data[end + i].toInt() and 255) }
        require(crc32(data, 0, end).toInt() == stored) { "Pack checksum mismatch" }
        val head = Bytes(data, 4, end)
        count = head.uv()
        val shared = head.uv()
        clusterCount = head.uv()
        val corrections = head.uv()
        perBlock = head.uv()
        perPartBlock = head.uv()
        val nameCount = head.uv()
        val tableSize = head.uv()
        val directorySize = head.uv()
        val textSize = head.uv()
        require(count in 1..MAX_COUNT && shared in 1..MAX_COUNT && nameCount in 1..MAX_COUNT) { "Invalid pack counts" }
        require(clusterCount in 1..1024 && corrections in 0..1024 && perBlock in 1..1024 && perPartBlock in 1..1024) { "Invalid pack layout" }
        val tablesAt = head.at
        groupOf = IntArray(clusterCount + 1) { head.u8() }
        tables = Array(CONTEXTS) { Table(IntArray(head.uv().also { n -> require(n in 1..4096) }) { head.uv() }) }
        require(head.at == tablesAt + clusterCount + 1 + tableSize && groupOf.all { it < 8 }) { "Invalid pack tables" }
        val directoryAt = head.at
        val r = Coder(data, directoryAt, tables)
        partSize = IntArray(shared)
        partLabel = IntArray(shared)
        for (i in 0 until shared) {
            partSize[i] = limit(r.count(SIZE) + 1, MAX_STROKES)
            partLabel[i] = r.count(LABEL)
        }
        val blocks = (count + perBlock - 1) / perBlock
        var last = 0
        firstOf = IntArray(blocks) { last += r.count(START); last }
        val long = data.decodeToString(directoryAt + directorySize, directoryAt + directorySize + textSize).split('\n').iterator()
        last = 0
        names = Array(nameCount) { last += r.number(GLYPH); if (last == 0) long.next() else scalarString(last) }
        // What is left: a layout with a dot for each part, then the characters built that way.
        for (line in long) {
            val end = line.indexOfFirst { it != '.' && it !in OPERATORS }
            if (end <= 0) continue
            val layout = line.substring(0, end)
            require(isLayout(layout)) { "Invalid pack layouts" }
            var i = end
            while (i < line.length) { val n = if (line[i].isHighSurrogate()) 2 else 1; layouts[line.substring(i, minOf(i + n, line.length))] = layout; i += n }
        }
        val sizes = arrayOf(blocks, (shared + perPartBlock - 1) / perPartBlock, clusterCount + corrections).map { n -> IntArray(n) { r.count(BYTES) } }
        r.finish(directoryAt + directorySize)
        var at = directoryAt + directorySize + textSize
        fun offsets(row: IntArray) = IntArray(row.size + 1) { if (it > 0) at += row[it - 1]; at }
        modelAt = offsets(sizes[2])
        partAt = offsets(sizes[1])
        blockAt = offsets(sizes[0])
        require(at == end) { "Pack length mismatch" }
        clusters = arrayOfNulls(clusterCount + corrections)
    }

    /** All characters in code-point order. Reads every recipe, so call it off the main thread. */
    public fun characters(): List<String> {
        val out = ArrayList<String>(count)
        for (b in firstOf.indices) scan(b, -1) { out += scalarString(it) }
        return out
    }

    public fun strokeOrder(character: String): StrokeOrder? = read(character)?.order

    /** The character with both groupings of its strokes, or null if the pack lacks it. */
    public fun read(character: String): PackedCharacter? = try {
        build(character)
    } catch (failure: IndexOutOfBoundsException) {
        throw IllegalArgumentException("Corrupt pack: index out of range", failure)
    }

    /** The character taken apart level by level, down to its smallest parts, or null if the pack lacks it. */
    public fun parts(character: String): CharacterPart? = try {
        find(character)?.let { found -> var budget = MAX_PARTS; divide(character, List(found.recipe.owner.size) { it }, found.recipe, 0) { require(budget-- > 0) { "Corrupt pack: too many parts" } } }
    } catch (failure: IndexOutOfBoundsException) {
        throw IllegalArgumentException("Corrupt pack: index out of range", failure)
    }

    private fun divide(label: String, strokes: List<Int>, recipe: Recipe?, depth: Int, spend: () -> Unit): CharacterPart {
        spend()
        require(depth < MAX_DEPTH) { "Corrupt pack: parts without end" }
        if (recipe == null || recipe.children.size < 2) return CharacterPart(label, null, strokes, emptyList())
        val fits = strokes.size == recipe.childOf.size
        val parts = recipe.children.mapIndexed { q, child ->
            val mine = if (fits) strokes.filterIndexed { i, _ -> recipe.childOf[i] == q } else emptyList()
            divide(child.label, mine, find(child.label)?.recipe, depth + 1, spend)
        }
        val layout = layouts[label] ?: return CharacterPart(label, operator(recipe.operator), strokes, parts)
        require(layout.count { it == '.' } == parts.size) { "Corrupt pack: layout does not fit" }
        var at = 0
        var next = 0
        fun group(): CharacterPart {
            val op = layout[at++]
            if (op == '.') return parts[next++]
            val inside = List(arity(op)) { group() }
            return CharacterPart(op + inside.joinToString("") { it.label }, op.toString(), inside.flatMap { it.strokes }.sorted(), inside)
        }
        val whole = group()
        return CharacterPart(label, whole.operator, strokes, whole.children)
    }

    private fun build(character: String): PackedCharacter? {
        val found = find(character) ?: return null
        val recipe = found.recipe
        val own = HashMap<Int, Array<DoubleArray>>()
        val lastOwn = recipe.parts.maxOf { it.own }
        for (k in 0..lastOwn) {
            val drawn = strokes(found.reader, found.ownSizes[k])
            if (recipe.parts.any { it.own == k }) own[k] = drawn
        }
        val placed = Array(recipe.parts.size) { k ->
            val p = recipe.parts[k]
            if (p.own >= 0) own.getValue(p.own) else place(shared(p.ref), p.box!!, p.weights!!)
        }
        val next = IntArray(placed.size)
        val strokes = List(recipe.owner.size) { i ->
            val k = recipe.owner[i]
            val v = placed[k][next[k]++]
            Stroke(i, outline(v), List(MEDIAN) { m -> GlyphPoint(v[(SIDES + m) * 2].toFloat(), (StrokeOrder.GLYPH_Y_BASE - v[(SIDES + m) * 2 + 1]).toFloat()) }, recipe.radical[i], k)
        }
        return PackedCharacter(StrokeOrder(character, strokes, recipe.parts.map { names[it.label] }), operator(recipe.operator), recipe.children, recipe.childOf.asList())
    }

    // ---- recipes

    private fun find(character: String): Found? {
        val cp = scalarCodePoint(character) ?: return null
        var low = 0
        var high = firstOf.size - 1
        while (low < high) {
            val mid = (low + high + 1) ushr 1
            if (firstOf[mid] <= cp) low = mid else high = mid - 1
        }
        return scan(low, cp) {}
    }

    private class PartUse(val own: Int, val ref: Int, val size: Int, val label: Int, val box: IntArray?, val weights: IntArray?)
    private class Recipe(val operator: Int, val parts: List<PartUse>, val owner: IntArray, val radical: BooleanArray, val children: List<StrokeChild>, val childOf: IntArray)
    private class Found(val recipe: Recipe, val reader: Coder, val ownSizes: List<Int>)

    private inline fun scan(block: Int, wanted: Int, seen: (Int) -> Unit): Found? {
        val r = Coder(data, blockAt[block], tables)
        val ownSizes = ArrayList<Int>()
        var before = IntArray(0)
        var cp = firstOf[block]
        var hit: Recipe? = null
        for (i in 0 until minOf(perBlock, count - block * perBlock)) {
            if (i > 0) cp += r.count(GAP) + 1
            val recipe = recipe(r, before, ownSizes, cp == wanted || wanted < 0)
            before = IntArray(recipe.parts.size) { recipe.parts[it].ref }
            if (cp == wanted) hit = recipe
            seen(cp)
        }
        return hit?.let { Found(it, r, ownSizes) }
    }

    private fun recipe(r: Coder, before: IntArray, ownSizes: MutableList<Int>, wanted: Boolean): Recipe {
        val n = limit(r.count(PARTS) + 1, MAX_STROKES)
        val op = r.symbol(OP)
        val parts = ArrayList<PartUse>(n)
        for (k in 0 until n) {
            val t = r.symbol(REF)
            if (t == 0) {
                val size = limit(r.count(SOLO) + 1, MAX_STROKES)
                parts += PartUse(ownSizes.size, -1, size, r.count(LABEL), null, null)
                ownSizes += size
                continue
            }
            val ref = if (t == 1 || t == 3) before[k] else r.count(RANK)
            val label = if (t > 2) r.count(LABEL) else partLabel[ref]
            val box = IntArray(4) { r.number(BOX + it) }
            var last = 0
            val weights = IntArray(partSize[ref]) { last = r.number(WEIGHTS + last.coerceIn(-2, 2) + 2); last }
            parts += PartUse(-1, ref, partSize[ref], label, box, weights)
        }
        val total = limit(parts.sumOf { it.size }, MAX_STROKES)
        val owner = IntArray(total)
        if (r.symbol(MIXED) == 1) {
            for (i in 0 until total) owner[i] = r.symbol(OWNER)
        } else {
            var i = 0
            for (k in 0 until n) repeat(parts[k].size) { owner[i++] = k }
        }
        val rad = r.count(RADICAL)
        val radical = BooleanArray(total) { if (rad == 1) r.raw(1) == 1 else owner[it] == rad - 2 }
        val kids = r.count(KIDS)
        val plain = kids and 1 == 0
        val childCount = limit(kids / 2 + 1, MAX_STROKES)
        val of = IntArray(if (plain) n else total) { if (childCount == 1) 0 else r.symbol(KID) }
        val children = ArrayList<StrokeChild>(childCount)
        for (q in 0 until childCount) {
            val o = r.symbol(KID_OP)
            val label = if (r.symbol(NAMED) == 1) {
                val at = of.indexOf(q)
                parts[if (plain) at else owner[at]].label
            } else r.count(LABEL)
            if (wanted) children += StrokeChild(names[label], operator(o))
        }
        return Recipe(op, parts, owner, radical, children, if (plain) IntArray(total) { of[owner[it]] } else of)
    }

    // ---- shapes: 32 points along each side of a stroke, tips shared, then 8 along its centre; x, y pairs, y up

    private class Cluster(val mean: FloatArray, val guess: DoubleArray?, val directions: Array<FloatArray>, val classes: IntArray)

    private fun cluster(j: Int): Cluster {
        clusters[j]?.let { return it }
        val r = Coder(data, modelAt[j], tables)
        val n = limit(r.count(SHIFT), 64)
        val mean = FloatArray(POINTS * 2)
        r.running(MEAN, mean, 0.5f)
        val guess = if (j >= clusterCount) null else DoubleArray(30) { r.number(GUESS) * if (it % 15 == 0) 0.25 else 1.0 / 512 }
        val classes = IntArray(n)
        val directions = Array(n) {
            val shift = limit(r.count(SHIFT), 30)
            classes[it] = AMOUNT + limit(r.count(CLASS), NEXT - AMOUNT - 1)
            FloatArray(POINTS * 2).also { d -> r.running(BASIS, d, 1f / (1 shl shift)) }
        }
        r.finish(modelAt[j + 1])
        return Cluster(mean, guess, directions, classes).also { clusters[j] = it }
    }

    private fun shared(ref: Int): Array<DoubleArray> {
        val first = ref - ref % perPartBlock
        val r = Coder(data, partAt[ref / perPartBlock], tables)
        for (k in first until ref) strokes(r, partSize[k])
        return strokes(r, partSize[ref])
    }

    private fun strokes(r: Coder, n: Int): Array<DoubleArray> {
        var before = clusterCount
        val prev = DoubleArray(POINTS * 2)
        val f = DoubleArray(15)
        return Array(n) { i ->
            val j = r.symbol(groupOf[before])
            before = j
            val c = cluster(j)
            val v = DoubleArray(POINTS * 2) { c.mean[it].toDouble() }
            c.addTo(v, r)
            repeat(r.symbol(MORE)) {
                val extra = cluster(clusterCount + r.symbol(FINE))
                for (k in v.indices) v[k] += extra.mean[k]
                extra.addTo(v, r)
            }
            val start = if (i == 0) FIRST else NEXT
            val zx = r.number(start)
            val zy = r.number(start + 1)
            var x = 512.0
            var y = 388.0
            if (i > 0) {
                features(prev, v, f)
                x = 0.0
                y = 0.0
                for (k in 0 until 15) {
                    x += c.guess!![k] * f[k]
                    y += c.guess[15 + k] * f[k]
                }
            }
            x += zx * PLACE
            y += zy * PLACE
            for (k in 0 until POINTS) {
                v[2 * k] += x
                v[2 * k + 1] += y
            }
            v.copyInto(prev)
            val moves = r.count(MOVES)
            if (moves == WHOLE) {
                var a = 0
                var b = 0
                for (k in 0 until POINTS) {
                    a += r.number(EXACT)
                    b += r.number(EXACT)
                    v[2 * k] += a * PLACE
                    v[2 * k + 1] += b * PLACE
                }
            } else repeat(moves) {
                val at = r.raw(6)
                val dx = r.number(BUMP) * PLACE
                val dy = r.number(BUMP) * PLACE
                for (o in -2..2) {
                    val k = RING_POINT[(at + o + RING) % RING]
                    v[2 * k] += KERNEL[o + 2] * dx
                    v[2 * k + 1] += KERNEL[o + 2] * dy
                }
            }
            calm(v)
            v
        }
    }

    private fun Cluster.addTo(v: DoubleArray, r: Coder) {
        for (d in directions.indices) {
            val q = r.number(classes[d])
            if (q != 0) {
                val dir = directions[d]
                for (k in v.indices) v[k] += (q * dir[k]).toDouble()
            }
        }
    }

    private fun operator(i: Int): String? = if (i == 0) null else OPERATORS[i].toString()

    public companion object {
        public const val FORMAT_VERSION: Int = 1
        private const val MAX_SIZE = 64 * 1024 * 1024
        private const val MAX_COUNT = 200000
    }
}

/** No real character comes near this; it keeps a hostile file from asking for huge arrays. */
private const val MAX_STROKES = 255
/** No character has more than 8 levels or 26 parts. */
private const val MAX_DEPTH = 32
private const val MAX_PARTS = 2048
private fun limit(value: Int, most: Int): Int { require(value in 0..most) { "Corrupt pack: value out of range" }; return value }

private const val SIDE = 32
private const val SIDES = 64
private const val MEDIAN = 8
private const val POINTS = 72
private const val RING = 62
private const val PLACE = 2.0
private const val WHOLE = 3
private const val OPERATORS = " ⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽"
private val KERNEL = doubleArrayOf(0.2, 0.7, 1.0, 0.7, 0.2)

/** Outline order: down one side, back up the other; both tips belong to the first side. */
private val RING_POINT = IntArray(RING) { if (it < SIDE) it else SIDES - 2 - (it - SIDE) }

// Table numbers, in the order the pack stores them.
private const val AMOUNT = 8
private const val NEXT = 38
private const val FIRST = 40
private const val MOVES = 42
private const val BUMP = 43
private const val EXACT = 44
private const val MORE = 45
private const val FINE = 46
private const val BASIS = 47
private const val MEAN = 48
private const val SHIFT = 49
private const val CLASS = 50
private const val GUESS = 51
private const val SIZE = 52
private const val BYTES = 53
private const val LABEL = 54
private const val START = 55
private const val GLYPH = 56
private const val GAP = 57
private const val PARTS = 58
private const val OP = 59
private const val REF = 60
private const val RANK = 61
private const val BOX = 62
private const val WEIGHTS = 66
private const val SOLO = 71
private const val MIXED = 72
private const val OWNER = 73
private const val RADICAL = 74
private const val KIDS = 75
private const val KID = 76
private const val KID_OP = 77
private const val NAMED = 78
private const val CONTEXTS = 79

private fun features(prev: DoubleArray, cur: DoubleArray, f: DoubleArray) {
    f[0] = 1.0
    for (d in 0..1) {
        var a = prev[d]; var b = a
        var u = cur[d]; var v = u
        for (k in 1 until SIDES) {
            val p = prev[2 * k + d]
            if (p < a) a = p else if (p > b) b = p
            val q = cur[2 * k + d]
            if (q < u) u = q else if (q > v) v = q
        }
        f[1 + d] = (a + b) / 2
        f[3 + d] = b - a
        f[5 + d] = prev[d]
        f[7 + d] = prev[2 * (SIDE - 1) + d]
        f[9 + d] = v - u
        f[11 + d] = cur[d]
        f[13 + d] = cur[2 * (SIDE - 1) + d]
    }
}

/** Takes the ripple of rounding out of an edge, only where it runs evenly, so corners and tips stay. */
private fun calm(v: DoubleArray) {
    val n = RING
    var x = DoubleArray(n) { v[2 * RING_POINT[it]] }
    var y = DoubleArray(n) { v[2 * RING_POINT[it] + 1] }
    val ln = DoubleArray(n)
    val gentle = BooleanArray(n)
    repeat(2) {
        for (i in 0 until n) {
            val j = if (i + 1 == n) 0 else i + 1
            ln[i] = hypot(x[j] - x[i], y[j] - y[i])
        }
        for (i in 0 until n) {
            val h = if (i == 0) n - 1 else i - 1
            val j = if (i + 1 == n) 0 else i + 1
            gentle[i] = (x[i] - x[h]) * (x[j] - x[i]) + (y[i] - y[h]) * (y[j] - y[i]) > 0.9 * ln[i] * ln[h]
        }
        val nx = x.copyOf()
        val ny = y.copyOf()
        for (i in 0 until n) {
            val g = (i + n - 2) % n
            val h = (i + n - 1) % n
            val j = (i + 1) % n
            val k = (i + 2) % n
            if (!gentle[h] || !gentle[i] || !gentle[j]) continue
            val most = max(max(ln[g], ln[h]), max(ln[i], ln[j]))
            val least = minOf(minOf(ln[g], ln[h]), minOf(ln[i], ln[j]))
            if (most >= 2 * least) continue
            nx[i] = (10 * x[i] + 4 * (x[h] + x[j]) - x[g] - x[k]) / 16
            ny[i] = (10 * y[i] + 4 * (y[h] + y[j]) - y[g] - y[k]) / 16
        }
        x = nx
        y = ny
    }
    for (i in 0 until n) {
        v[2 * RING_POINT[i]] = x[i]
        v[2 * RING_POINT[i] + 1] = y[i]
    }
    for (d in 0..1) {
        v[2 * SIDE + d] = v[d]
        v[2 * (SIDES - 1) + d] = v[2 * (SIDE - 1) + d]
    }
}

/** Fits a shared part into its box and gives each stroke its weight. */
private fun place(strokes: Array<DoubleArray>, box: IntArray, weights: IntArray): Array<DoubleArray> {
    val s = DoubleArray(2)
    val t = DoubleArray(2)
    for (d in 0..1) {
        var a = Double.POSITIVE_INFINITY
        var b = Double.NEGATIVE_INFINITY
        for (v in strokes) for (k in 0 until SIDES) {
            val p = v[2 * k + d]
            if (p < a) a = p
            if (p > b) b = p
        }
        val mid = (a + b) / 2
        s[d] = 1 + box[2 * d + 1] * 3.0 / max(b - a, 1.0)
        t[d] = mid + box[2 * d] * 2.0 - mid * s[d]
    }
    return Array(strokes.size) { i ->
        val v = strokes[i]
        val out = DoubleArray(v.size) { v[it] * s[it and 1] }
        if (weights[i] != 0) {
            val f = exp(weights[i] * 0.08)
            for (k in 0 until SIDES) {
                val px = out[2 * k]
                val py = out[2 * k + 1]
                var best = Double.POSITIVE_INFINITY
                var nx = px
                var ny = py
                for (m in SIDES until POINTS - 1) {
                    val ax = out[2 * m]
                    val ay = out[2 * m + 1]
                    val dx = out[2 * m + 2] - ax
                    val dy = out[2 * m + 3] - ay
                    val u = (((px - ax) * dx + (py - ay) * dy) / max(dx * dx + dy * dy, 1e-6)).coerceIn(0.0, 1.0)
                    val qx = ax + u * dx
                    val qy = ay + u * dy
                    val e = (qx - px) * (qx - px) + (qy - py) * (qy - py)
                    if (e < best) {
                        best = e
                        nx = qx
                        ny = qy
                    }
                }
                out[2 * k] = nx + (px - nx) * f
                out[2 * k + 1] = ny + (py - ny) * f
            }
        }
        for (k in out.indices) out[k] += t[k and 1]
        out
    }
}

/** A smooth outline through the points that keeps corners and leaves out points the curve passes through anyway. */
private fun outline(v: DoubleArray): StrokeOutline {
    val n = RING
    val x = DoubleArray(n) { v[2 * RING_POINT[it]] }
    val y = DoubleArray(n) { v[2 * RING_POINT[it] + 1] }
    val ln = DoubleArray(n) { val j = (it + 1) % n; hypot(x[j] - x[it], y[j] - y[it]) }
    val tx = DoubleArray(n)
    val ty = DoubleArray(n)
    val sharp = BooleanArray(n)
    for (i in 0 until n) {
        val h = (i + n - 1) % n
        val j = (i + 1) % n
        val ax = x[i] - x[h]; val ay = y[i] - y[h]
        val bx = x[j] - x[i]; val by = y[j] - y[i]
        sharp[i] = ax * bx + ay * by < 0.5 * ln[i] * ln[h]
        val a = ln[i] / max(ln[h], 1e-6)
        val b = ln[h] / max(ln[i], 1e-6)
        val ux = ax * a + bx * b
        val uy = ay * a + by * b
        val l = max(hypot(ux, uy), 1e-9)
        tx[i] = ux / l
        ty[i] = uy / l
    }
    val c = DoubleArray(4)
    fun hands(a: Int, b: Int) {
        val dx = (x[b] - x[a]) / 3
        val dy = (y[b] - y[a]) / 3
        val third = hypot(dx, dy)
        c[0] = x[a] + if (sharp[a]) dx else tx[a] * third
        c[1] = y[a] + if (sharp[a]) dy else ty[a] * third
        c[2] = x[b] - if (sharp[b]) dx else tx[b] * third
        c[3] = y[b] - if (sharp[b]) dy else ty[b] * third
    }
    fun spare(a: Int, b: Int): Boolean {
        var whole = 0.0
        var i = a
        while (i != b) { whole += ln[i]; i = (i + 1) % n; if (i != b && sharp[i]) return false }
        hands(a, b)
        var at = ln[a]
        i = (a + 1) % n
        while (i != b) {
            val u = at / max(whole, 1e-9)
            val w = 1 - u
            val p = w * w * w; val q = 3 * w * w * u; val r = 3 * w * u * u; val s = u * u * u
            val ex = p * x[a] + q * c[0] + r * c[2] + s * x[b] - x[i]
            val ey = p * y[a] + q * c[1] + r * c[3] + s * y[b] - y[i]
            if (ex * ex + ey * ey > 0.25) return false
            at += ln[i]
            i = (i + 1) % n
        }
        return true
    }
    var keep = IntArray(n) { it }
    var size = n
    repeat(3) {
        val out = IntArray(size)
        out[0] = keep[0]
        var m = 1
        var k = 1
        while (k < size) {
            val after = keep[if (k + 1 == size) 0 else k + 1]
            if (size > 8 && spare(out[m - 1], after)) {
                if (k + 1 < size) out[m++] = after
                k += 2
            } else out[m++] = keep[k++]
        }
        keep = out
        size = m
    }
    val base = StrokeOrder.GLYPH_Y_BASE
    val commands = IntArray(size + 2) { OutlineCommand.CUBIC.ordinal }
    commands[0] = OutlineCommand.MOVE.ordinal
    commands[size + 1] = OutlineCommand.CLOSE.ordinal
    val out = FloatArray(2 + 6 * size)
    out[0] = x[keep[0]].toFloat()
    out[1] = base - y[keep[0]].toFloat()
    for (k in 0 until size) {
        val b = keep[if (k + 1 == size) 0 else k + 1]
        hands(keep[k], b)
        val o = 2 + 6 * k
        out[o] = c[0].toFloat(); out[o + 1] = base - c[1].toFloat()
        out[o + 2] = c[2].toFloat(); out[o + 3] = base - c[3].toFloat()
        out[o + 4] = x[b].toFloat(); out[o + 5] = base - y[b].toFloat()
    }
    return StrokeOutline(commands, out)
}

private fun hypot(x: Double, y: Double): Double = sqrt(x * x + y * y)

// ---- entropy decoding: static rANS with 12-bit tables; the state stays under 2^31

private class Table(frequencies: IntArray) {
    val start = IntArray(frequencies.size + 1)
    private var symbolAt: ByteArray? = null

    init {
        for (i in frequencies.indices) start[i + 1] = start[i] + frequencies[i]
        require(start.last() == 4096) { "Invalid table" }
    }

    fun symbol(slot: Int): Int {
        if (start.size <= 5) { var s = 0; while (start[s + 1] <= slot) s++; return s }
        // where each 1/256 of the range begins; a short walk finds the rest
        val first = symbolAt ?: ByteArray(256).also { t ->
            var s = 0
            for (i in 0 until 256) { while (start[s + 1] <= i * 16) s++; t[i] = s.toByte() }
            symbolAt = t
        }
        var s = first[slot ushr 4].toInt() and 255
        while (start[s + 1] <= slot) s++
        return s
    }
}

private class Coder(private val d: ByteArray, begin: Int, private val tables: Array<Table>) {
    private var at = begin + 4
    private var x = (byte(begin) shl 24) or (byte(begin + 1) shl 16) or (byte(begin + 2) shl 8) or byte(begin + 3)

    private fun byte(i: Int): Int { require(i < d.size) { "Truncated pack" }; return d[i].toInt() and 255 }

    fun symbol(context: Int): Int {
        val t = tables[context]
        val slot = x and 4095
        val s = t.symbol(slot)
        val from = t.start[s]
        x = (t.start[s + 1] - from) * (x ushr 12) + slot - from
        while (x < LOW) x = (x shl 8) or byte(at++)
        return s
    }

    fun raw(bits: Int): Int {
        if (bits > 12) {
            val low = raw(12)
            return (raw(bits - 12) shl 12) or low
        }
        val v = x and ((1 shl bits) - 1)
        x = x ushr bits
        while (x < LOW) x = (x shl 8) or byte(at++)
        return v
    }

    private fun wide(bucket: Int): Int {
        var bits = 1
        var base = 0
        for (k in 0 until bucket) {
            base += 1 shl bits
            bits = 1 + (k + 1) / 2
        }
        require(bits <= 24) { "Invalid number" }
        return base + raw(bits)
    }

    fun number(context: Int): Int {
        val t = symbol(context)
        if (t < 15) return if (t and 1 == 1) -(t + 1) / 2 else t / 2
        val v = 8 + wide((t - 15) / 2)
        return if ((t - 15) and 1 == 1) -v else v
    }

    fun count(context: Int): Int {
        val t = symbol(context)
        return if (t < 12) t else 12 + wide(t - 12)
    }

    /** x, y pairs stored as steps from the pair before. */
    fun running(context: Int, into: FloatArray, scale: Float) {
        var a = 0
        var b = 0
        for (i in into.indices step 2) {
            a += number(context)
            b += number(context)
            into[i] = a * scale
            into[i + 1] = b * scale
        }
    }

    /** The state must return to where the writer began: catches any misread. */
    fun finish(end: Int) { require(x == LOW && at == end) { "Corrupt pack block" } }

    private companion object { const val LOW = 1 shl 23 }
}

private class Bytes(private val d: ByteArray, var at: Int, private val end: Int) {
    fun u8(): Int { require(at < end) { "Truncated pack" }; return d[at++].toInt() and 255 }
    fun uv(): Int {
        var v = 0
        var shift = 0
        while (true) {
            val b = u8()
            require(shift < 28) { "Number too long" }
            v = v or ((b and 127) shl shift)
            if (b < 128) return v
            shift += 7
        }
    }
}

private fun arity(op: Char): Int = if (op == '⿲' || op == '⿳') 3 else 2

/** Exactly one whole layout, and no longer than a real one could be. */
private fun isLayout(text: String): Boolean {
    var open = 1
    for ((i, c) in text.withIndex()) {
        open += if (c == '.') -1 else if (c == ' ') return false else arity(c) - 1
        if (open == 0) return i == text.length - 1 && i < 64
    }
    return false
}
