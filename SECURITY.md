# Security

Please report a security problem privately, with
[a GitHub security advisory](https://github.com/carr-engineering/shenzhen-hanzi-animator-kmp/security/advisories/new),
not in a public issue. Say which package and version, and how to reproduce it. Fixes go into the newest version.

## What the libraries do

- They never send anything. The web and React Native readers request only the stroke file at the address your app gives them.
- They treat the stroke file as untrusted: every size and position is checked against fixed limits, and a checksum is
  verified. A damaged file gives an error, never a crash or endless loop. Tests in Kotlin, JavaScript and Dart feed each
  reader hundreds of damaged files.
- They run no code from data, and write no files.
- `@hanzi-animator/core` and the Flutter package have no third-party dependencies. The canvas package needs only core;
  the React Native package needs core and, from your app, `react-native-svg`. In December 2026 `npm audit` lists open
  advisories for the CSS helpers inside `react-native-svg`; our view does not use them.

The checksum finds damage, not tampering. If your app downloads a stroke file, use HTTPS and compare its SHA-256 with
the one in `tools/fixtures/strokes.json` of the release you use.
