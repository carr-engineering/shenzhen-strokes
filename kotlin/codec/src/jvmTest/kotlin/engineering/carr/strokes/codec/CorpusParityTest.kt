package engineering.carr.strokes.codec

import engineering.carr.strokes.json.StrokeOrderJson
import java.io.File
import java.util.zip.GZIPInputStream
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlin.test.*

/**
 * Runs against the source corpus, the committed component layer and the generated
 * archive (strokes/tools/prepare_bundled_data.sh): geometry comes from the corpus, component metadata from the layer.
 */
class CorpusParityTest {
    @Test fun completeCorpusMatchesValidatedSourceIncludingComponents() {
        val root = File(requireNotNull(System.getProperty("hanzi.repositoryRoot")))
        val source = File(root,"strokes/fixtures/source-data.json.gz")
        val layerFile = File(root,"strokes/fixtures/component-units.json")
        val packed = File(root,"strokes/build/source-packs/androidMain/resources/strokes/all.hzb")
        val json = GZIPInputStream(source.inputStream()).bufferedReader().use { it.readText() }
        val objects = Json.parseToJsonElement(json) as JsonObject
        val layer = Json.parseToJsonElement(layerFile.readText()).jsonObject.getValue("characters").jsonObject
        val archive = BinaryStrokeArchive(GZIPInputStream(packed.inputStream()).use { it.readBytes() })
        assertEquals(9574, objects.size)
        assertEquals(objects.keys, layer.keys)
        assertEquals(objects.keys, archive.characters().toSet())
        for ((character, obj) in objects) {
            val record = layer.getValue(character).jsonObject
            val merged = JsonObject((obj as JsonObject) + COMPONENT_FIELDS.associateWith { record.getValue(it) })
            val expected = StrokeOrderJson.fromJsonObject(character, merged)
            val actual = requireNotNull(archive.strokeOrder(character))
            assertEquals(expected, actual, "Lossless corpus mismatch for $character")
        }
    }

    private companion object {
        val COMPONENT_FIELDS = listOf("components", "strokeComponents", "radStrokes")
    }
}
