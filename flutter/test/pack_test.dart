import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shenzhen_strokes/shenzhen_strokes.dart';

final bytes = File('assets/strokes.hzp').readAsBytesSync();
dynamic fixture(String name) => jsonDecode(utf8
    .decode(gzip.decode(File('../strokes/fixtures/$name').readAsBytesSync())));
List<double> doubles(dynamic v) =>
    [for (final n in v as List) (n as num).toDouble()];
List<Offset> points(dynamic v) {
  final d = doubles(v);
  return [for (var i = 0; i < d.length; i += 2) Offset(d[i], d[i + 1])];
}

List<Object?> row(CharacterPart p) =>
    [p.label, p.operator, p.strokes, p.children.map(row).toList()];

void main() {
  final pack = StrokePack(bytes);

  test('draws the same characters as the reference reader', () {
    final rows = fixture('strokepack-parity.json.gz') as Map<String, dynamic>;
    expect(rows.length, greaterThan(50));
    var worst = 0.0;
    rows.forEach((character, want) {
      final got = pack.read(character)!;
      expect(got.operator ?? '', want['op'], reason: character);
      expect(got.components, want['parts'], reason: character);
      expect([for (final s in got.strokes) s.componentIndex], want['owner'],
          reason: character);
      expect(
          [for (final s in got.strokes) s.isRadical ? 1 : 0], want['radical'],
          reason: character);
      expect(got.childOfStroke, want['child'], reason: character);
      expect(row(pack.parts(character)!), want['tree'], reason: character);
      expect([
        for (final c in got.children) [c.operator ?? '', c.label]
      ], want['children'], reason: character);
      expect(got.strokes.length, (want['strokes'] as List).length);
      for (var i = 0; i < got.strokes.length; i++) {
        for (final (a, b) in [
          (got.strokes[i].curves, doubles(want['strokes'][i][0])),
          (got.strokes[i].median, doubles(want['strokes'][i][1]))
        ]) {
          expect(a.length, b.length, reason: '$character $i');
          for (var k = 0; k < a.length; k++) {
            worst = max(worst, (a[k] - b[k]).abs());
          }
        }
      }
    });
    expect(worst, lessThan(0.02));
  });

  test('reads every character, and each can be animated and practised', () {
    final info = jsonDecode(File('assets/strokes.json').readAsStringSync())
        as Map<String, dynamic>;
    final all = pack.characters();
    expect(all.length, info['characters']);
    expect(all.toSet().length, all.length);
    for (final character in all) {
      final order = pack.read(character)!;
      expect(StrokeSession(order).supportsPractice, isTrue, reason: character);
      expect(
          order.strokes
              .every((s) => s.curves.every((v) => v > -200 && v < 1224)),
          isTrue,
          reason: character);
    }
  });

  test('unknown and odd input gives null', () {
    for (final text in ['Z', '', '永永', '\ud800', '😀']) {
      expect(pack.read(text), isNull);
      expect(pack.parts(text), isNull);
    }
  });

  test('refuses a file that was cut short or damaged', () {
    for (final cut in [0, 10, 31, 1000, bytes.length - 1]) {
      expect(() => StrokePack(Uint8List.sublistView(bytes, 0, cut)),
          throwsFormatException);
    }
    expect(() => StrokePack(Uint8List.fromList(bytes)..[500000] ^= 1),
        throwsFormatException);
  });

  test('a hostile file with a valid checksum is refused or stays within limits',
      () {
    final random = Random(7);
    var refused = 0, drawn = 0;
    for (var round = 0; round < 150; round++) {
      final bad = Uint8List.fromList(bytes),
          where = [20314, 70000, bytes.length - 4][round % 3];
      for (var k = random.nextInt(6); k >= 0; k--) {
        bad[4 + random.nextInt(where - 4)] = random.nextInt(256);
      }
      ByteData.sublistView(bad)
          .setUint32(bad.length - 4, crc(bad, bad.length - 4));
      StrokePack open;
      try {
        open = StrokePack(bad);
      } on FormatException {
        refused++;
        continue;
      }
      for (final character in '永龘的我'.split('')) {
        try {
          final order = open.read(character);
          if (order == null) continue;
          expect(order.strokes.length, lessThanOrEqualTo(255));
          drawn++;
        } on FormatException {
          refused++;
        }
      }
    }
    expect(refused, greaterThan(50));
    expect(drawn, greaterThan(50));
  });

  test('judges strokes and times playback as the Kotlin library does', () {
    var tries = 0;
    for (final row in fixture('session-parity.json.gz') as List) {
      final order =
          StrokeOrder(character: row['character'] as String, strokes: [
        for (final m in row['medians'] as List)
          Stroke(
              curves: Float64List(0), median: Float64List.fromList(doubles(m)))
      ]);
      final medians = [for (final m in row['medians'] as List) points(m)];
      for (final t in row['tries'] as List) {
        final leniency = (t['leniency'] as num).toDouble();
        final session = StrokeSession(order,
            recognition: RecognitionOptions(leniency: leniency),
            hintAfterMistakes: 100)
          ..outlineVisible = false
          ..startQuiz();
        // Reach the stroke with perfect ones, then judge the recorded trace.
        for (var i = 0; i < (t['stroke'] as int); i++) {
          expect(session.submitStroke(medians[i]).accepted, isTrue,
              reason: '${row['character']} $i');
        }
        session.outlineVisible = t['outline'] as bool;
        expect(
            session.submitStroke(points(t['trace'])).status.name.toLowerCase(),
            (t['status'] as String).toLowerCase(),
            reason: '${row['character']} $t');
        tries++;
      }
      for (final f in row['frames'] as List) {
        final session = StrokeSession(order)..play();
        session.advance(Duration(milliseconds: f[0] as int));
        final want = doubles(f[1]);
        for (var i = 0; i < want.length; i++) {
          expect(session.progress(i), closeTo(want[i], 0.005));
        }
      }
    }
    expect(tries, greaterThanOrEqualTo(1000));
  });
}

int crc(Uint8List d, int end) {
  var crc = 0xffffffff;
  for (var i = 0; i < end; i++) {
    crc ^= d[i];
    for (var k = 0; k < 8; k++) {
      crc = crc.isOdd ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1;
    }
  }
  return crc ^ 0xffffffff;
}
