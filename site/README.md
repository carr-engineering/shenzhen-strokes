# Demo site

[szstrokes.carr.engineering](https://szstrokes.carr.engineering): every character, and the four libraries running live.
Plain files, with no server code, cookies or tracking.

```sh
python3 tools/update_strokes.py
(cd js && npm ci && npm run build)
(cd flutter/example && flutter build web --release --no-web-resources-cdn --base-href /run/flutter/)
./gradlew :sample:wasmJsBrowserDistribution
node site/build.mjs && python3 site/serve.py   # http://127.0.0.1:8099
```

The build keeps the Flutter and Kotlin demos of the last build when their own folders are gone.
`site/dist` is the finished site. `site/deploy.sh USER@HOST` uploads it; [Caddyfile](Caddyfile) is the server's configuration.

`unihan.tsv` holds the readings and meanings, made by `unihan.py` from the Unihan database. Unihan has no
decompositions, so the parts are the library's own; each part's reading and meaning is from Unihan.

`brand/` holds the icon, 笔画 written with our own strokes (`brand/make_icon.py`), and the heading font.
