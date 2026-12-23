import 'dart:async';
import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shenzhen_strokes/shenzhen_strokes.dart';

final bytes = File('assets/strokes.hzp').readAsBytesSync();
HanziStrokes strokes() => HanziStrokes.from(() async => bytes);
Widget page(Widget child) => Directionality(
    textDirection: TextDirection.ltr,
    child:
        Center(child: RepaintBoundary(key: const Key('shot'), child: child)));

Future<int> ink(WidgetTester tester, Color color, {String? save}) async =>
    (await tester.runAsync(() async {
      final image = await tester
          .renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')))
          .toImage();
      final data = (await image.toByteData())!.buffer.asUint32List();
      final folder = Platform.environment['HANZI_SHOTS'];
      if (save != null && folder != null) {
        File('$folder/$save.png').writeAsBytesSync(
            (await image.toByteData(format: ui.ImageByteFormat.png))!
                .buffer
                .asUint8List());
      }
      final v = color.toARGB32(),
          want = (v & 0xff00ff00) | ((v & 0xff) << 16) | ((v >> 16) & 0xff);
      return data.where((p) => p == want).length;
    }))!;

void main() {
  testWidgets('the packaged file loads', (tester) async {
    final order = await tester.runAsync(() => HanziStrokes().load('永'));
    expect(order!.strokes.length, 5);
  });

  testWidgets('plays to the end, then rests', (tester) async {
    final controller = HanziController(), states = <HanziLoadState>[];
    await tester.pumpWidget(page(HanziView('永',
        strokes: strokes(),
        controller: controller,
        onLoadState: (s, _) => states.add(s))));
    await tester.pump();
    expect(states, [HanziLoadState.loading, HanziLoadState.loaded]);
    expect(controller.session!.isPlaying, isTrue);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
    expect(controller.session!.progress(0), 1);
    expect(controller.session!.progress(4), 0);
    await ink(tester, HanziStyle.light.stroke, save: 'flutter-playing');
    controller.pause();
    await tester.pump(const Duration(seconds: 9));
    expect(controller.session!.progress(4), 0);
    controller.play();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(controller.session!.progress(4), 0,
        reason: 'carries on, does not jump');
    await tester.pumpAndSettle();
    expect(controller.session!.progress(4), 1);
    expect(
        await ink(tester, HanziStyle.light.componentColors[1],
            save: 'flutter-done'),
        greaterThan(3000));
  });

  testWidgets('practice by finger: a wrong stroke, a hint, then all of them',
      (tester) async {
    final results = <StrokeStatus>[],
        controller = HanziController(),
        source = strokes();
    List<int>? mistakes;
    await tester.pumpWidget(page(HanziView('十',
        strokes: source,
        controller: controller,
        start: HanziStart.quiz,
        onStrokeResult: (r) => results.add(r.status),
        onComplete: (_, m) => mistakes = m)));
    await tester.pump();
    final order = (await source.load('十'))!;
    final corner = tester.getTopLeft(find.byType(HanziView));
    Future<void> draw(int i, {bool backwards = false}) async {
      final m = order.strokes[i].median;
      var at = [
        for (var k = 0; k < m.length; k += 2)
          corner + const Offset(12, 12) + Offset(m[k], m[k + 1]) * (256 / 1024)
      ];
      if (backwards) at = at.reversed.toList();
      final finger = await tester.startGesture(at.first);
      for (final p in at.skip(1)) {
        await finger.moveTo(p);
      }
      await finger.up();
      await tester.pump();
    }

    await draw(0, backwards: true);
    await draw(0, backwards: true);
    expect(controller.session!.hintVisible, isTrue);
    await tester.pump(const Duration(milliseconds: 600));
    await ink(tester, HanziStyle.light.stroke, save: 'flutter-hint');
    await tester.pumpAndSettle();
    await draw(0);
    await draw(1);
    expect(results, [
      StrokeStatus.reversed,
      StrokeStatus.reversed,
      StrokeStatus.accepted,
      StrokeStatus.accepted
    ]);
    expect(mistakes, [2, 0]);
    await tester.pumpAndSettle();
  });

  testWidgets(
      'a stroke does not scroll the list around it, and playback does not block scrolling',
      (tester) async {
    final controller = HanziController(), scroll = ScrollController();
    await tester.pumpWidget(Directionality(
      textDirection: TextDirection.ltr,
      child: ListView(controller: scroll, children: [
        HanziView('十',
            strokes: strokes(), controller: controller, start: HanziStart.quiz),
        const SizedBox(height: 3000)
      ]),
    ));
    await tester.pump();
    await tester.drag(find.byType(HanziView), const Offset(0, -100));
    await tester.pumpAndSettle();
    expect(scroll.offset, 0);
    controller.revealAll();
    await tester.drag(find.byType(HanziView), const Offset(0, -100));
    await tester.pumpAndSettle();
    expect(scroll.offset, greaterThan(0));
  });

  testWidgets('missing characters, broken files, changes and disposal',
      (tester) async {
    final states = <HanziLoadState>[], source = strokes();
    Widget view(String c, HanziStrokes s) =>
        page(HanziView(c, strokes: s, onLoadState: (x, _) => states.add(x)));
    await tester.pumpWidget(view('Z', source));
    await tester.pump();
    expect(states.last, HanziLoadState.missing);
    final slow = Completer<Uint8List>(),
        later = HanziStrokes.from(() => slow.future);
    await tester.pumpWidget(view('永', later));
    await tester.pumpWidget(view('我', later)); // the first is overtaken
    slow.complete(bytes);
    await tester.pump();
    await tester.pump();
    expect(states.where((s) => s == HanziLoadState.loaded).length, 1);
    final broken = HanziStrokes.from(() async => Uint8List(100));
    await tester.pumpWidget(view('我', broken));
    await tester.pump();
    expect(states.last, HanziLoadState.error);
    final never = Completer<Uint8List>();
    await tester.pumpWidget(view('永', HanziStrokes.from(() => never.future)));
    await tester.pumpWidget(const SizedBox()); // gone while loading
    never.complete(bytes);
    await tester.pumpAndSettle();
    expect(states.where((s) => s == HanziLoadState.loaded).length, 1);
    expect(tester.takeException(), isNull);
  });
}
