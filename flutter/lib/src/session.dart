import 'dart:ui' show Offset;

import 'recognizer.dart';
import 'types.dart';

export 'recognizer.dart' show RecognitionOptions, StrokeStatus;

enum HanziMode { idle, animating, quiz }

/// Playback timing. By default a stroke takes longer the longer it is.
class AnimationOptions {
  const AnimationOptions(
      {this.strokeDuration,
      this.minStrokeDuration = const Duration(milliseconds: 280),
      this.maxStrokeDuration = const Duration(milliseconds: 850),
      this.speed = 1,
      this.pause = const Duration(milliseconds: 120),
      this.loop = false})
      : assert(speed > 0);

  /// Gives every stroke the same time.
  final Duration? strokeDuration;
  final Duration minStrokeDuration, maxStrokeDuration;
  final double speed;

  /// Between two strokes.
  final Duration pause;
  final bool loop;
}

class StrokeResult {
  const StrokeResult(this.status,
      {required this.complete, required this.totalMistakes});
  final StrokeStatus status;
  final bool complete;
  final int totalMistakes;
  bool get accepted => status == StrokeStatus.accepted;
}

/// Playback, stepping and practice for one character, ported from StrokeSession.kt. Holds no timer and draws nothing.
class StrokeSession {
  StrokeSession(this.order,
      {AnimationOptions animation = const AnimationOptions(),
      this.recognition = const RecognitionOptions(),
      this.hintAfterMistakes = 2})
      : _loop = animation.loop,
        assert(hintAfterMistakes > 0) {
    if (order.strokes.isEmpty) throw ArgumentError('A character needs strokes');
    for (final s in order.strokes) {
      if (s.median.length.isOdd || s.median.any((v) => !v.isFinite)) {
        throw ArgumentError('Invalid centre line');
      }
      final line = [
        for (var i = 0; i < s.median.length; i += 2)
          Offset(s.median[i], s.median[i + 1])
      ];
      _medians.add(line);
      final wanted =
          ((polylineLength(line) + 600) / (3 * animation.speed)).round();
      final least = animation.minStrokeDuration.inMilliseconds,
          most = animation.maxStrokeDuration.inMilliseconds;
      final duration = animation.strokeDuration?.inMilliseconds ??
          (wanted < least
              ? least
              : wanted > most
                  ? most
                  : wanted);
      if (duration <= 0) {
        throw ArgumentError('Stroke durations must be positive');
      }
      _starts.add(_total);
      _durations.add(duration);
      _total += duration + animation.pause.inMilliseconds;
    }
    _total -= animation.pause.inMilliseconds;
    _clear();
  }

  final StrokeOrder order;
  final RecognitionOptions recognition;
  final int hintAfterMistakes;
  final bool _loop;
  final List<List<Offset>> _medians = [];
  final List<int> _starts = [], _durations = [];
  int _total = 0, _revealed = 0, _current = 0, _mistakesHere = 0;
  List<int> _mistakes = const [];
  HanziMode _mode = HanziMode.idle;
  Duration _elapsed = Duration.zero;
  bool _playing = false, _hint = false, _complete = false;
  bool outlineVisible = true;

  HanziMode get mode => _mode;
  bool get isPlaying => _playing;
  Duration get elapsed => _elapsed;
  int get currentStroke => _current;
  bool get hintVisible => _hint;
  bool get isComplete => _complete;
  int get totalMistakes => _mistakes.fold(0, (a, b) => a + b);
  List<int> get mistakesPerStroke => List.unmodifiable(_mistakes);
  late final bool supportsPractice =
      _medians.every((m) => m.any((p) => (p - m.first).distance > 1));

  /// 0 to 1: how much of a stroke is drawn now.
  double progress(int stroke) {
    if (_mode == HanziMode.animating) {
      final at = _loop && _total > 0
          ? _elapsed.inMilliseconds % _total
          : _elapsed.inMilliseconds;
      return ((at - _starts[stroke]) / _durations[stroke]).clamp(0.0, 1.0);
    }
    return stroke <
            (_mode == HanziMode.idle
                ? _revealed
                : _complete
                    ? order.strokes.length
                    : _current)
        ? 1
        : 0;
  }

  /// Starts, or carries on after [pause].
  void play() {
    final elapsed = _mode == HanziMode.animating ? _elapsed : Duration.zero;
    _clear();
    _mode = HanziMode.animating;
    _playing = true;
    _elapsed = elapsed;
  }

  void pause() => _playing = false;

  /// [elapsed] counts from the start of playback, including the time before a pause.
  void advance(Duration elapsed) {
    if (!_playing) return;
    _elapsed = elapsed.isNegative ? Duration.zero : elapsed;
    if (!_loop && _elapsed.inMilliseconds >= _total) revealAll();
  }

  void stepForward() => _reveal(_revealed + 1);
  void stepBackward() => _reveal(_revealed - 1);
  void revealAll() => _reveal(order.strokes.length);
  void reset() => _reveal(0);

  /// Returns false when the character has no usable centre lines to compare with.
  bool startQuiz() {
    reset();
    if (supportsPractice) _mode = HanziMode.quiz;
    return supportsPractice;
  }

  void showHint() {
    if (_mode == HanziMode.quiz && !_complete) _hint = true;
  }

  /// Takes one drawn stroke in glyph units (1024 box, y down).
  StrokeResult submitStroke(List<Offset> trace) {
    if (_mode != HanziMode.quiz || _complete) {
      return _result(StrokeStatus.emptyInput);
    }
    if (trace.any((p) => !p.isFinite)) {
      throw ArgumentError('Trace points must be finite');
    }
    final status =
        recognize(trace, _medians, _current, outlineVisible, recognition);
    if (status == StrokeStatus.accepted) {
      _mistakesHere = 0;
      _hint = false;
      if (_current == order.strokes.length - 1) {
        _complete = true;
      } else {
        _current++;
      }
    } else if (status != StrokeStatus.emptyInput &&
        status != StrokeStatus.missingExpectedMedian) {
      _mistakes[_current]++;
      if (++_mistakesHere >= hintAfterMistakes) _hint = true;
    }
    return _result(status);
  }

  StrokeResult _result(StrokeStatus status) =>
      StrokeResult(status, complete: _complete, totalMistakes: totalMistakes);

  void _reveal(int count) {
    _clear();
    _revealed = count.clamp(0, order.strokes.length);
  }

  void _clear() {
    _mode = HanziMode.idle;
    _playing = false;
    _elapsed = Duration.zero;
    _revealed = 0;
    _current = 0;
    _mistakesHere = 0;
    _mistakes = List.filled(order.strokes.length, 0);
    _hint = false;
    _complete = false;
  }
}
