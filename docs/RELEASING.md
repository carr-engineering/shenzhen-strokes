# Releasing

Push to `main`. [release.yml](../.github/workflows/release.yml) then:

1. runs every test, for all four libraries;
2. builds [strokes.carr.engineering](https://strokes.carr.engineering), uploads it and checks the live copy. If the check
   fails, it puts the site before back;
3. if a package changed, adds a tag and a GitHub release. A change to the site, the docs or the examples updates only the site.

It then starts [publish.yml](../.github/workflows/publish.yml) on that tag, which sends the packages to the registries that are
switched on. If one fails, or you switch one on later, start that workflow again on the tag: it skips what is already there.

A published version can't be replaced. To fix one, push the fix; it gets the next number.

## Versions

`YYYY.MMDD.N`: the UTC date and the number of the release on that day. `2026.1223.2` is the second release of 23 December
2026, and 5 January is `2027.105.1`. All packages of a release have the same version. Git holds `0.0.0`; the workflow
writes the version ([version.py](../.github/scripts/version.py)).

A date can't show a breaking change, so say it in the commit's first line: those lines become the release notes.

## Switching on a registry

Each needs its owner's account, once.

| | npm | pub.dev | Maven Central |
| --- | --- | --- | --- |
| Packages | `@carr-engineering/shenzhen-strokes-data`, `core`, `web`, `react-native` | `shenzhen_strokes` | `engineering.carr:shenzhen-strokes-…`, 7 modules |
| Stored password | None | None | Access token and signing key |
| First version | By hand | By hand | By the workflow |
| Variable | `PUBLISH_NPM` | `PUBLISH_PUB` | `PUBLISH_MAVEN` |

Set the variable to `true` under Settings → Secrets and variables → Actions → Variables, when the steps below are done.

For a first version by hand, check out the release's tag and prepare it:

```sh
python3 .github/scripts/version.py set 2026.1223.1 && python3 strokes/update.py
```

**npm**

1. Create the organisation `carr-engineering` on npmjs.com.
2. In `js/`: `npm login`, `npm ci && npm run build`, then
   `npm publish --workspace data --workspace core --workspace web --workspace react-native`.
3. Let GitHub publish the later versions, once for each package:

   ```sh
   for p in data core web react-native; do
     npx npm@11 trust github @carr-engineering/shenzhen-strokes-$p --file publish.yml \
       --repo carr-engineering/shenzhen-strokes --env npm --allow-publish --yes
   done
   ```

**pub.dev**

1. On pub.dev create the publisher `carr.engineering`; Google Search Console proves that you own the domain.
2. In `flutter/`: `flutter pub publish`, signed in with the same Google account. Then move the package to the publisher.
3. On the package's Admin page switch on publishing from GitHub Actions: repository `carr-engineering/shenzhen-strokes`,
   tag pattern `v{{version}}`, environment `pub.dev`. Tick `workflow_dispatch` events; `push` events aren't needed.

**Maven Central**

1. On central.sonatype.com add the namespace `engineering.carr`, and put the key it shows into a DNS TXT record of
   `carr.engineering`.
2. Make a user token there, and an RSA GPG key whose public half is on `keyserver.ubuntu.com`.
3. Add the repository secrets `MAVEN_CENTRAL_USERNAME`, `MAVEN_CENTRAL_PASSWORD`, `SIGNING_KEY` (the exported private key)
   and `SIGNING_KEY_PASSWORD`.

## The site's key

The secret `SITE_DEPLOY_KEY` signs in to the server as `strokes-deploy`, which can only upload a site and switch to it
([strokes-deploy](../site/server/strokes-deploy)). Without it the workflow tests and stops there.

## Not covered by the tests

Phones. Before a big change, try animation and practice on an Android phone and an iPhone. The iPhone simulator
tests need a Mac, so no release waits for them: start the **iPhone** workflow by hand (`gh workflow run ios.yml`).

Every package with drawings must carry the Arphic licence and notices, and this repository must keep the source data and
tools they were made with ([third-party record](THIRD_PARTY.md)).
