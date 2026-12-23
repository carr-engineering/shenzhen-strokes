# Releasing

Nothing is published automatically. Each registry needs its owner's account.

## Versions

- **Code:** `libraryVersion` in `gradle.properties`, `version` in `js/{core,canvas,react-native}/package.json` and in
  `flutter/pubspec.yaml`. Keep them equal, including the exact `@hanzi-animator/core` dependency.
- **Strokes:** `tools/update_strokes.py` sets the version of `@hanzi-animator/strokes`. New drawings alone need a new
  `@hanzi-animator/strokes`, and a new last number for Flutter and `bundled-data`, which contain the file.

## Before

The automatic checks (`.github/workflows/ci.yml`) must pass on the commit you release. They run the tests of all three
engines, build the samples, use the published Kotlin artifacts from a separate build, and look inside the npm and pub
packages. They do not run on phones: try animation and practice on an Android phone and an iPhone.

## npm

Publish from a GitHub Actions job with trusted publishing, so no token is stored and each package shows which commit it
came from (`provenance` is already on):

```sh
cd js && npm ci && npm run build && npm test
npm publish --workspace strokes --workspace core --workspace canvas --workspace react-native
```

The `@hanzi-animator` organisation must exist first.

## pub.dev

```sh
cd flutter && flutter pub publish --dry-run && flutter pub publish
```

## Maven Central

```sh
./gradlew publishAllPublicationsToMavenCentralRepository \
  -PpublicationRepositoryUrl=https://github.com/carr-engineering/shenzhen-hanzi-animator-kmp
```

Credentials come from the environment: `ORG_GRADLE_PROJECT_mavenCentralUsername`,
`ORG_GRADLE_PROJECT_mavenCentralPassword`, `ORG_GRADLE_PROJECT_signingInMemoryKey` and its password. The account must own
the `engineering.carr` namespace. `integration-smoke/run.sh` tests the same artifacts locally first.

## After

Tag the commit, change the notice in `README.md` and on the demo site, and deploy the site (`site/README.md`).

Every package with drawings must carry the Arphic licence and notices, and this repository must keep the source data and
tools they were made with ([third-party record](THIRD_PARTY.md)).
