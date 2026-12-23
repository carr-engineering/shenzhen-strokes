# Kotlin Multiplatform

Stroke order animation and practice with Compose Multiplatform for Android (API 24+), iOS (15+), desktop and web, or
without any user interface. Built with Kotlin 2.4.10. Desktop apps need Java 11 or later; iOS apps need Xcode 26 or later
to build.

```kotlin
commonMain.dependencies {
    implementation("engineering.carr:shenzhen-strokes-compose:VERSION")
    implementation("engineering.carr:shenzhen-strokes-bundled-data:VERSION")
}
```

`VERSION` is the newest one under [Releases](https://github.com/carr-engineering/shenzhen-strokes/releases).

Create one provider for your app and pass it to your screens:

```kotlin
val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

// Android
val strokes = BundledStrokeOrderProvider(scope, androidBundledDataSource(applicationContext.assets))
// iOS, desktop and web
val strokes = BundledStrokeOrderProvider(scope)

@Composable
fun Practice() = HanziStrokePractice(
    character = "永",
    provider = strokes,
    onQuizComplete = { println(it.totalMistakes) },
)
```

`HanziStrokeAnimation` only plays. For your own screens use `rememberStrokeOrderController` with `StrokeOrderCanvas`,
or `HanziGlyph` for a still character. The `loading`, `missing` and `error` slots take your own content, and every label
can be translated. `StrokeOrderDefaults.style(dark = …)` sets the colours.

## Modules

All are `engineering.carr:shenzhen-strokes-…`, all with the same version.

| Module | Holds | Needs |
| --- | --- | --- |
| `core` | Strokes, animation timing, recognition, `StrokeSession` | Kotlin only |
| `codec` | Readers for the stroke file and the older HZB1 archives | core |
| `data` | Loading and caching, for a stroke file you supply | codec, coroutines |
| `bundled-data` | The 1.2 MB stroke file and its readers for each platform | data |
| `compose` | Compose views and controls | core, Compose Foundation |
| `material3` | Colours and controls from Material 3 | compose, Material 3 |
| `json` | Import of Hanzi Writer JSON | core, kotlinx.serialization |

## Where the stroke file goes

- **Android:** in the library's assets; nothing to do.
- **Desktop:** on the classpath; nothing to do.
- **iOS:** Kotlin frameworks do not carry resources. Copy the `strokes` and `licenses` folders from
  `bundled-data-VERSION-ios-data.zip` into your app bundle. `iosBundledDataSource(bundle, basePath)` reads them from another place.
- **Web:** serve the `strokes` and `licenses` folders from `bundled-data-VERSION-web-data.zip` beside your page.

Your own file: `PackedStrokeOrderProvider(source, scope)` from `data`, with a source that returns the bytes.

## Parts of a character

```kotlin
val root = strokes.parts("湖") // children: 氵 and 胡; those of 胡: 古 and 月; and so on
```

Every `CharacterPart` has a label, its layout (`operator`, such as ⿰), its children, and its strokes as indexes into the
character's own, for colouring or tapping it.

## Without a user interface

`StrokeSession(order)` holds playback and practice. Call `play()`, then `advanceAnimation(elapsedMillis)` with the time
since the start, and draw again after each change. `submitStroke(points)` judges a stroke. Points are in a 1024 × 1024
square, y down. A session belongs to one thread.

Android apps need an R8 that understands Kotlin 2.4: see [r8-toolchain.md](r8-toolchain.md).
