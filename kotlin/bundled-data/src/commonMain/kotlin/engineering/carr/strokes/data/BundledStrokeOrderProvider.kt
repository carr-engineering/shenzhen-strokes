package engineering.carr.strokes.data

import engineering.carr.strokes.codec.CharacterPart
import engineering.carr.strokes.codec.PackedCharacter
import engineering.carr.strokes.core.StrokeOrder
import kotlinx.coroutines.CoroutineScope
import kotlin.random.Random

/**
 * The strokes that come with this library: about 25,000 characters in one 1.1 MB file.
 *
 * The file is read once, on first use, and stays packed in memory; each character is built when it is
 * asked for. The application supplies [scope] and owns it. Android must supply [androidBundledDataSource]
 * with its AssetManager; iOS, JVM and browsers use the platform reader by default. The last [keep]
 * characters stay decoded.
 */
public class BundledStrokeOrderProvider(
    scope: CoroutineScope,
    source: StrokeDataSource = platformBundledDataSource(),
    keep: Int = 64,
) : StrokeOrderProvider {
    private val pack = PackedStrokeOrderProvider(source, scope, keep = keep)

    override suspend fun strokeOrder(character: String): StrokeOrder? = pack.strokeOrder(character)

    /** The character with both groupings of its strokes: by smallest part and by direct child. */
    public suspend fun character(character: String): PackedCharacter? = pack.character(character)

    /** The character taken apart level by level, down to its smallest parts, or null if there is no drawing. */
    public suspend fun parts(character: String): CharacterPart? = pack.parts(character)

    /** All characters in code-point order. */
    public suspend fun availableCharacters(): List<String> = pack.availableCharacters()

    public suspend fun randomCharacter(random: Random = Random.Default): String? = availableCharacters().randomOrNull(random)

    /** Forgets the decoded characters; the packed file stays. */
    public suspend fun clearCache(): Unit = pack.clearCache()
}

/** The default resource reader. Android applications should supply an explicit AssetManager reader. */
public expect fun platformBundledDataSource(): StrokeDataSource
