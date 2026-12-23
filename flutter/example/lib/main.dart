import 'dart:js_interop';

import 'package:flutter/widgets.dart';
import 'package:shenzhen_strokes/shenzhen_strokes.dart';
import 'package:web/web.dart' as web;

/// A web page with one character, used by the demo site: `#c=永&mode=play` or `mode=quiz`.
void main() => runApp(const Example());

class Example extends StatefulWidget {
  const Example({super.key});
  @override
  State<Example> createState() => _ExampleState();
}

class _ExampleState extends State<Example> {
  final controller = HanziController();
  late (String, bool) request = _read();
  late final _listener = ((web.Event _) {
    final next = _read();
    if (next.$1 == request.$1) {
      next.$2 ? controller.startQuiz() : controller.play();
    }
    setState(() => request = next);
  }).toJS;

  (String, bool) _read() {
    final hash = web.window.location.hash,
        values = Uri.splitQueryString(
            hash.startsWith('#') ? hash.substring(1) : hash);
    return (values['c'] ?? '永', values['mode'] == 'quiz');
  }

  @override
  void initState() {
    super.initState();
    web.window.addEventListener('hashchange', _listener);
  }

  @override
  void dispose() {
    web.window.removeEventListener('hashchange', _listener);
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Directionality(
        textDirection: TextDirection.ltr,
        child: LayoutBuilder(
          builder: (context, box) => Align(
            alignment: Alignment.topCenter,
            child: HanziView(request.$1,
                controller: controller,
                size: box.biggest.shortestSide,
                start: request.$2 ? HanziStart.quiz : HanziStart.play),
          ),
        ),
      );
}
