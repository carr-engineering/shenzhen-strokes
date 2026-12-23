import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/widgets.dart';

import 'session.dart';
import 'strokes.dart';
import 'types.dart';

/// Colours and pen widths; widths are in glyph units (the box is 1024 wide).
@immutable
class HanziStyle {
  const HanziStyle({
    this.background = const Color(0xFFFAF9F5),
    this.outline = const Color(0x29283D32),
    this.stroke = const Color(0xFF283D32),
    this.radical = const Color(0xFF3F6D50),
    this.hint = const Color(0x943F6D50),
    this.trace = const Color(0xFF9E7338),
    this.error = const Color(0xFFB34235),
    this.grid = const Color(0x29283D32),
    this.showGrid = true,
    this.componentColors = const [
      Color(0xFF283D32),
      Color(0xFF3F6D50),
      Color(0xFF9E7338),
      Color(0xFF625C3D),
      Color(0xFF718861),
      Color(0xFFAE8B57)
    ],
    this.revealWidth = 200,
    this.traceWidth = 34,
    this.medianStartExtension = 100,
  });

  static const light = HanziStyle();
  static const dark = HanziStyle(
    background: Color(0xFF171C18),
    outline: Color(0x29D0DBCD),
    stroke: Color(0xFFD0DBCD),
    radical: Color(0xFF9FC39F),
    hint: Color(0x949FC39F),
    trace: Color(0xFFD3AE6C),
    error: Color(0xFFEA8A7F),
    grid: Color(0x29D0DBCD),
    componentColors: [
      Color(0xFFD0DBCD),
      Color(0xFF9FC39F),
      Color(0xFFD3AE6C),
      Color(0xFFACA77E),
      Color(0xFF7FAA84),
      Color(0xFFC2A078)
    ],
  );

  final Color background, outline, stroke, radical, hint, trace, error, grid;
  final bool showGrid;

  /// One colour per part of the character. Leave empty to colour the radical only.
  final List<Color> componentColors;
  final double revealWidth, traceWidth, medianStartExtension;
}

enum HanziStart { play, quiz, full, none }

enum HanziLoadState { loading, missing, loaded, error }

/// Controls the [HanziView] it is given to, and tells listeners when its state changes.
class HanziController extends ChangeNotifier {
  _HanziViewState? _view;

  /// Playback and practice state, or null while nothing is loaded. Use the methods below to change it.
  StrokeSession? get session => _view?._session;

  void play() => _view?._act((s) => s.play());
  void pause() => _view?._act((s) => s.pause());
  void stepForward() => _view?._act((s) => s.stepForward());
  void stepBackward() => _view?._act((s) => s.stepBackward());
  void revealAll() => _view?._act((s) => s.revealAll());
  void reset() => _view?._act((s) => s.reset());
  void startQuiz() => _view?._act((s) => s.startQuiz());
  void showHint() => _view?._act((s) => s.showHint());

  void _changed() => notifyListeners();
}

/// Shows a character's strokes, plays them in order and lets the user practise them by finger.
class HanziView extends StatefulWidget {
  const HanziView(
    this.character, {
    super.key,
    this.controller,
    this.strokes,
    this.size = 280,
    this.padding = 12,
    this.start = HanziStart.play,
    this.showOutline = true,
    this.style = HanziStyle.light,
    this.animation = const AnimationOptions(),
    this.recognition = const RecognitionOptions(),
    this.hintAfterMistakes = 2,
    this.semanticLabel,
    this.onLoadState,
    this.onStrokeResult,
    this.onComplete,
  });

  final String character;
  final HanziController? controller;

  /// Where strokes come from; [HanziStrokes.instance] unless given.
  final HanziStrokes? strokes;

  /// Width and height.
  final double size;
  final double padding;

  /// What to do when a character has loaded.
  final HanziStart start;
  final bool showOutline;
  final HanziStyle style;

  /// Read when a character loads, as are [recognition] and [hintAfterMistakes].
  final AnimationOptions animation;
  final RecognitionOptions recognition;
  final int hintAfterMistakes;
  final String? semanticLabel;
  final void Function(HanziLoadState state, Object? error)? onLoadState;
  final ValueChanged<StrokeResult>? onStrokeResult;
  final void Function(int totalMistakes, List<int> mistakesPerStroke)?
      onComplete;

  @override
  State<HanziView> createState() => _HanziViewState();
}

const _hintTime = Duration(milliseconds: 520),
    _flashTime = Duration(milliseconds: 220);

class _HanziViewState extends State<HanziView>
    with SingleTickerProviderStateMixin {
  late final Ticker _ticker = createTicker(_tick);
  final _repaint = _Repaint();
  StrokeSession? _session;
  _Drawing? _drawing;
  int _request = 0;
  int? _pointer;
  List<Offset> _trace = const [];

  // Times on the ticker's clock, which starts again whenever the ticker does; null until its next tick.
  Duration _now = Duration.zero;
  Duration? _playFrom, _hintFrom, _flashFrom;
  bool _flash = false;

  HanziStrokes get _strokes => widget.strokes ?? HanziStrokes.instance;

  @override
  void initState() {
    super.initState();
    widget.controller?._view = this;
    _load();
  }

  @override
  void didUpdateWidget(HanziView old) {
    super.didUpdateWidget(old);
    if (old.controller != widget.controller) {
      if (old.controller?._view == this) old.controller?._view = null;
      widget.controller?._view = this;
    }
    if (old.character != widget.character ||
        (old.strokes ?? HanziStrokes.instance) != _strokes) {
      _load();
    } else {
      _session?.outlineVisible = widget.showOutline;
    }
  }

  @override
  void dispose() {
    _request++;
    if (widget.controller?._view == this) widget.controller?._view = null;
    _ticker.dispose();
    _repaint.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final request = ++_request;
    _ticker.stop();
    _session = null;
    _drawing = null;
    _clearInput();
    // Callbacks run after the build that started this, so they may call setState.
    await Future<void>.value();
    bool current() => mounted && request == _request;
    if (!current()) return;
    widget.onLoadState?.call(HanziLoadState.loading, null);
    try {
      final order = await _strokes.load(widget.character);
      if (!current()) return;
      if (order == null) {
        widget.onLoadState?.call(HanziLoadState.missing, null);
        return;
      }
      final session = StrokeSession(order,
          animation: widget.animation,
          recognition: widget.recognition,
          hintAfterMistakes: widget.hintAfterMistakes)
        ..outlineVisible = widget.showOutline;
      setState(() {
        _session = session;
        _drawing = _Drawing(order);
      });
      widget.onLoadState?.call(HanziLoadState.loaded, null);
      if (!current()) return;
      _act((s) {
        switch (widget.start) {
          case HanziStart.play:
            s.play();
          case HanziStart.quiz:
            s.startQuiz();
          case HanziStart.full:
            s.revealAll();
          case HanziStart.none:
        }
      });
    } catch (error) {
      if (current()) widget.onLoadState?.call(HanziLoadState.error, error);
    }
  }

  void _clearInput() {
    _trace = const [];
    _pointer = null;
    _flash = false;
    _playFrom = _hintFrom = _flashFrom = null;
  }

  void _act(void Function(StrokeSession session) work) {
    final session = _session;
    if (session == null) return;
    _clearInput();
    work(session);
    _changed();
  }

  void _changed() {
    final session = _session;
    if (session == null) return;
    if (!session.hintVisible) _hintFrom = null;
    final moving = session.isPlaying ||
        _flash ||
        (session.hintVisible && _hintFrom == null);
    if (moving && !_ticker.isActive) {
      _now = Duration.zero;
      _playFrom = null;
      _ticker.start();
    }
    _repaint.now();
    widget.controller?._changed();
  }

  void _tick(Duration now) {
    final session = _session;
    if (session == null) return _ticker.stop();
    _now = now;
    if (session.isPlaying) {
      session.advance(now - (_playFrom ??= now - session.elapsed));
      widget.controller?._changed();
    }
    if (_flash && now - (_flashFrom ??= now) >= _flashTime) {
      _flash = false;
      _flashFrom = null;
      _trace = const [];
    }
    final hinting =
        session.hintVisible && now - (_hintFrom ??= now) < _hintTime;
    _repaint.now();
    if (!session.isPlaying && !_flash && !hinting && _session == session) {
      _ticker.stop();
      if (_hintFrom != null) {
        _hintFrom = -_hintTime; // stays fully drawn when the clock starts again
      }
    }
  }

  bool get _drawable =>
      _session?.mode == HanziMode.quiz && !_session!.isComplete;
  double get _scale => 1024 / math.max(1, widget.size - 2 * widget.padding);
  Offset _glyph(Offset at) =>
      (at - Offset(widget.padding, widget.padding)) * _scale;

  void _down(PointerDownEvent e) {
    if (_pointer != null || !_drawable) return;
    _pointer = e.pointer;
    _flash = false;
    _flashFrom = null;
    _trace = [_glyph(e.localPosition)];
    _repaint.now();
  }

  void _move(PointerMoveEvent e) {
    if (e.pointer != _pointer) return;
    _trace = [..._trace, _glyph(e.localPosition)];
    _repaint.now();
  }

  void _up(PointerUpEvent e) {
    final session = _session;
    if (e.pointer != _pointer || session == null) return;
    _pointer = null;
    final result = session.submitStroke([..._trace, _glyph(e.localPosition)]);
    final summary = (session.totalMistakes, session.mistakesPerStroke);
    if (result.accepted || result.status == StrokeStatus.emptyInput) {
      _trace = const [];
    } else {
      _flash = true;
    }
    _changed();
    widget.onStrokeResult?.call(result);
    if (result.accepted && result.complete) {
      widget.onComplete?.call(summary.$1, summary.$2);
    }
  }

  void _cancel(PointerCancelEvent e) {
    if (e.pointer != _pointer) return;
    _pointer = null;
    _trace = const [];
    _repaint.now();
  }

  @override
  Widget build(BuildContext context) => Semantics(
        label: widget.semanticLabel ?? widget.character,
        image: true,
        // Wins drags from a surrounding list while practising, so that a stroke does not scroll the page.
        child: RawGestureDetector(
          gestures: {
            _DrawRecognizer:
                GestureRecognizerFactoryWithHandlers<_DrawRecognizer>(
                    () => _DrawRecognizer(), (r) => r.wanted = () => _drawable),
          },
          child: Listener(
            behavior: HitTestBehavior.opaque,
            onPointerDown: _down,
            onPointerMove: _move,
            onPointerUp: _up,
            onPointerCancel: _cancel,
            child: RepaintBoundary(
                child: CustomPaint(
                    size: Size.square(widget.size),
                    painter: _Painter(this, widget.style, widget.padding))),
          ),
        ),
      );
}

class _DrawRecognizer extends EagerGestureRecognizer {
  bool Function() wanted = () => false;
  @override
  bool isPointerAllowed(PointerDownEvent event) =>
      wanted() && super.isPointerAllowed(event);
}

class _Repaint extends ChangeNotifier {
  void now() => notifyListeners();
}

/// Paths of a character, built once.
class _Drawing {
  _Drawing(this.order)
      : outlines = [for (final s in order.strokes) _outline(s)],
        lines = [
          for (final s in order.strokes)
            [
              for (var i = 0; i < s.median.length; i += 2)
                Offset(s.median[i], s.median[i + 1])
            ],
        ];
  final StrokeOrder order;
  final List<Path> outlines;
  final List<List<Offset>> lines;

  static Path _outline(Stroke stroke) {
    final c = stroke.curves, path = Path()..fillType = PathFillType.nonZero;
    if (c.length < 2) return path;
    path.moveTo(c[0], c[1]);
    for (var i = 2; i + 5 < c.length; i += 6) {
      path.cubicTo(c[i], c[i + 1], c[i + 2], c[i + 3], c[i + 4], c[i + 5]);
    }
    return path..close();
  }
}

/// The first [share] of a line, begun a little earlier so that the round pen covers the stroke's start.
Path _penPath(List<Offset> points, double share, double before) {
  final path = Path();
  if (points.length < 2) return path;
  var left = 0.0;
  for (var i = 1; i < points.length; i++) {
    left += (points[i] - points[i - 1]).distance;
  }
  left *= share;
  final first = points[1] - points[0],
      start = first.distance == 0
          ? points[0]
          : points[0] - first / first.distance * before;
  path
    ..moveTo(start.dx, start.dy)
    ..lineTo(points[0].dx, points[0].dy);
  for (var i = 1; i < points.length && left > 0; i++) {
    final step = points[i] - points[i - 1], size = step.distance;
    final to = size <= left ? points[i] : points[i - 1] + step * (left / size);
    path.lineTo(to.dx, to.dy);
    left -= size;
  }
  return path;
}

class _Painter extends CustomPainter {
  _Painter(this.view, this.style, this.padding) : super(repaint: view._repaint);
  final _HanziViewState view;
  final HanziStyle style;
  final double padding;

  @override
  void paint(Canvas canvas, Size size) {
    final scale = 1024 / math.max(1, size.width - 2 * padding);
    canvas.drawRect(Offset.zero & size, Paint()..color = style.background);
    canvas.clipRect(Offset.zero & size);
    canvas.translate(padding, padding);
    canvas.scale(1 / scale);
    if (style.showGrid) _grid(canvas, scale);
    final session = view._session, drawing = view._drawing;
    if (session == null || drawing == null) return;
    Paint pen(Color color, double width) => Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    void partly(int i, double share, Color color) {
      canvas.save();
      canvas.clipPath(drawing.outlines[i]);
      canvas.drawPath(
          _penPath(drawing.lines[i], share, style.medianStartExtension),
          pen(color, style.revealWidth));
      canvas.restore();
    }

    for (var i = 0; i < drawing.outlines.length; i++) {
      final progress = session.progress(i), color = _color(drawing.order, i);
      if (session.outlineVisible) {
        canvas.drawPath(drawing.outlines[i], Paint()..color = style.outline);
      }
      if (progress >= 1) {
        canvas.drawPath(drawing.outlines[i], Paint()..color = color);
      } else if (progress > 0) {
        partly(i, progress, color);
      }
      if (i == session.currentStroke &&
          session.mode == HanziMode.quiz &&
          session.hintVisible) {
        final from = view._hintFrom;
        final share = from == null
            ? 0.0
            : from.isNegative
                ? 1.0
                : ((view._now - from).inMicroseconds / _hintTime.inMicroseconds)
                    .clamp(0.0, 1.0);
        if (share > 0) partly(i, share, style.hint);
      }
    }
    if (session.isComplete) {
      canvas.drawRect(const Rect.fromLTWH(0, 0, 1024, 1024),
          pen(style.radical, 4 * scale)..strokeJoin = StrokeJoin.miter);
    }
    final trace = view._trace;
    if (trace.length > 1) {
      canvas.drawPath(Path()..addPolygon(trace, false),
          pen(view._flash ? style.error : style.trace, style.traceWidth));
    }
  }

  Color _color(StrokeOrder order, int i) {
    final stroke = order.strokes[i],
        colors = style.componentColors,
        part = stroke.componentIndex;
    if (order.components.isNotEmpty && colors.isNotEmpty) {
      return part == null ? style.stroke : colors[part % colors.length];
    }
    return stroke.isRadical ? style.radical : style.stroke;
  }

  void _grid(Canvas canvas, double scale) {
    final paint = Paint()
      ..color = style.grid
      ..strokeWidth = 2 * scale;
    void dashed(Offset a, Offset b) {
      final length = (b - a).distance, step = (b - a) / length;
      for (var at = 0.0; at < length; at += 13 * scale) {
        canvas.drawLine(
            a + step * at, a + step * math.min(at + 8 * scale, length), paint);
      }
    }

    dashed(Offset.zero, const Offset(1024, 1024));
    dashed(const Offset(1024, 0), const Offset(0, 1024));
    dashed(const Offset(512, 0), const Offset(512, 1024));
    dashed(const Offset(0, 512), const Offset(1024, 512));
  }

  @override
  bool shouldRepaint(_Painter old) =>
      old.style != style || old.padding != padding || old.view != view;
}
