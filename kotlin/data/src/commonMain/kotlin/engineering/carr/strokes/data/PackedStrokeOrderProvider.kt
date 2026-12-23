package engineering.carr.strokes.data

import engineering.carr.strokes.codec.CharacterPart
import engineering.carr.strokes.codec.PackedCharacter
import engineering.carr.strokes.codec.StrokePack
import engineering.carr.strokes.core.StrokeOrder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.async
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/**
 * Draws characters from one stroke pack, each when it is asked for.
 *
 * The pack is read from [source] once, on first use, and stays in memory packed (about 1 MB for
 * 25,000 characters). Nothing is written to disk. [scope] belongs to the application; a failed
 * read is retried by the next request. The last [keep] characters stay decoded.
 */
public class PackedStrokeOrderProvider(
    private val source: StrokeDataSource,
    private val scope: CoroutineScope,
    private val resourceKey: String = "strokes.hzp",
    private val keep: Int = 64,
) : StrokeOrderProvider {
    init { require(keep >= 0) { "keep must be non-negative" } }

    private val state = Mutex()
    private val turn = Mutex()
    private var opening: Deferred<Result<StrokePack>>? = null
    private val recent = LinkedHashMap<String, PackedCharacter>()

    override suspend fun strokeOrder(character: String): StrokeOrder? = character(character)?.order

    /** The character with both groupings of its strokes: by smallest part and by direct child. */
    public suspend fun character(character: String): PackedCharacter? {
        val key = firstCharacterKey(character) ?: return null
        state.withLock { recent.remove(key)?.let { recent[key] = it; return it } }
        val pack = pack()
        val found = withContext(Dispatchers.Default) { turn.withLock { pack.read(key) } } ?: return null
        if (keep > 0) state.withLock {
            recent[key] = found
            while (recent.size > keep) recent.remove(recent.keys.first())
        }
        return found
    }

    /** The character taken apart level by level, down to its smallest parts, or null if there is no drawing. */
    public suspend fun parts(character: String): CharacterPart? {
        val key = firstCharacterKey(character) ?: return null
        val pack = pack()
        return withContext(Dispatchers.Default) { turn.withLock { pack.parts(key) } }
    }

    /** All characters in code-point order. */
    public suspend fun availableCharacters(): List<String> {
        val pack = pack()
        return withContext(Dispatchers.Default) { turn.withLock { pack.characters() } }
    }

    /** Opens the pack ahead of the first character, for example while a screen loads. */
    public suspend fun warmUp() { pack() }

    /** Forgets the decoded characters; the pack itself stays. */
    public suspend fun clearCache(): Unit = state.withLock { recent.clear() }

    private suspend fun pack(): StrokePack {
        val work = state.withLock {
            opening ?: scope.async {
                try {
                    Result.success(withContext(Dispatchers.Default) { StrokePack(source.read(resourceKey)) })
                } catch (failure: Throwable) {
                    withContext(NonCancellable) { state.withLock { opening = null } }
                    Result.failure(failure)
                }
            }.also { opening = it }
        }
        return work.await().getOrThrow()
    }
}
