import 'dart:math' as math;
import 'dart:ui' show Offset;

/// What the judge made of a drawn stroke.
enum StrokeStatus {
  accepted,
  emptyInput,
  missingExpectedMedian,
  tooShort,
  reversed,
  wrongStart,
  wrongEnd,
  wrongStrokeOrder,
  badLength,
  offPath
}

/// How forgiving the judge is. Distances are in glyph units (the box is 1024 wide); a [leniency] above 1 accepts looser strokes.
class RecognitionOptions {
  const RecognitionOptions({
    this.leniency = 1,
    this.startTolerance = 250,
    this.endTolerance = 250,
    this.averageDistanceTolerance = 350,
    this.outlineVisibleDistanceMultiplier = 0.5,
    this.maxDistanceTolerance = 260,
    this.coverageDistanceTolerance = 150,
    this.minCoverage = 0.6,
    this.minLengthRatio = 0.35,
    this.maxLengthRatio = 2.35,
    this.frechetTolerance = 0.4,
    this.laterStrokeDistanceAdvantage = 8,
  }) : assert(leniency > 0 &&
            maxLengthRatio >= minLengthRatio &&
            minCoverage <= 1);
  final double leniency,
      startTolerance,
      endTolerance,
      averageDistanceTolerance,
      outlineVisibleDistanceMultiplier,
      maxDistanceTolerance;
  final double coverageDistanceTolerance,
      minCoverage,
      minLengthRatio,
      maxLengthRatio,
      frechetTolerance,
      laterStrokeDistanceAdvantage;
}

typedef _Match = ({StrokeStatus status, double averageDistance});
const _samples = 30;

/// Matches a trace against one stroke; also notices strokes drawn backwards or out of order. Ported from StrokeRecognizer.kt.
StrokeStatus recognize(List<Offset> trace, List<List<Offset>> medians,
    int index, bool outlineVisible, RecognitionOptions o) {
  final input = _distinct(trace), expected = _distinct(medians[index]);
  final result = _match(input, expected, outlineVisible, o);
  if (result.status == StrokeStatus.emptyInput ||
      result.status == StrokeStatus.missingExpectedMedian) {
    return result.status;
  }
  if (result.status != StrokeStatus.accepted) {
    final backwards =
        _match(input.reversed.toList(), expected, outlineVisible, o);
    return backwards.status == StrokeStatus.accepted
        ? StrokeStatus.reversed
        : result.status;
  }
  for (final later in medians.skip(index + 1)) {
    final other = _match(input, _distinct(later), outlineVisible, o);
    if (other.status == StrokeStatus.accepted &&
        other.averageDistance + o.laterStrokeDistanceAdvantage <
            result.averageDistance) {
      return StrokeStatus.wrongStrokeOrder;
    }
  }
  return StrokeStatus.accepted;
}

_Match _match(List<Offset> input, List<Offset> expected, bool outlineVisible,
    RecognitionOptions o) {
  _Match no(StrokeStatus status) =>
      (status: status, averageDistance: double.infinity);
  if (input.length < 2) return no(StrokeStatus.emptyInput);
  if (expected.length < 2) return no(StrokeStatus.missingExpectedMedian);
  final inputLength = polylineLength(input),
      expectedLength = polylineLength(expected);
  if ((input.first - expected.first).distance > o.startTolerance * o.leniency) {
    return no(StrokeStatus.wrongStart);
  }
  if ((input.last - expected.last).distance > o.endTolerance * o.leniency) {
    return no(StrokeStatus.wrongEnd);
  }
  if ((inputLength + 25) / (expectedLength + 25) * o.leniency <
      o.minLengthRatio) {
    return no(StrokeStatus.tooShort);
  }
  if (inputLength / expectedLength > o.maxLengthRatio * o.leniency) {
    return no(StrokeStatus.badLength);
  }
  final inputSamples = _resample(input), expectedSamples = _resample(expected);
  final distances = [
    for (final p in inputSamples) _toPolyline(p, expectedSamples)
  ];
  final average = _average(distances);
  final covered = expectedSamples
      .where((p) =>
          _toPolyline(p, inputSamples) <=
          o.coverageDistanceTolerance * o.leniency)
      .length;
  final accepted = average <=
          o.averageDistanceTolerance *
              (outlineVisible ? o.outlineVisibleDistanceMultiplier : 1) *
              o.leniency &&
      distances.reduce(math.max) <= o.maxDistanceTolerance * o.leniency &&
      covered / _samples >= o.minCoverage / math.max(o.leniency, 1) &&
      _direction(input, expected) > 0 &&
      _shape(input, expected) <= o.frechetTolerance * o.leniency;
  return (
    status: accepted ? StrokeStatus.accepted : StrokeStatus.offPath,
    averageDistance: average
  );
}

double _average(Iterable<double> values) =>
    values.reduce((a, b) => a + b) / values.length;

double polylineLength(List<Offset> points) {
  var total = 0.0;
  for (var i = 1; i < points.length; i++) {
    total += (points[i] - points[i - 1]).distance;
  }
  return total;
}

List<Offset> _distinct(List<Offset> points) {
  final out = <Offset>[];
  for (final p in points) {
    if (out.isEmpty || (out.last - p).distance > 1) out.add(p);
  }
  return out;
}

List<Offset> _resample(List<Offset> points) {
  final at = [0.0];
  for (var i = 1; i < points.length; i++) {
    at.add(at.last + (points[i] - points[i - 1]).distance);
  }
  var k = 1;
  final out = <Offset>[];
  for (var i = 0; i < _samples; i++) {
    final target = i == _samples - 1 ? at.last : at.last / (_samples - 1) * i;
    while (k < at.length - 1 && at[k] < target) {
      k++;
    }
    final size = at[k] - at[k - 1];
    out.add(size == 0
        ? points[k]
        : Offset.lerp(points[k - 1], points[k],
            ((target - at[k - 1]) / size).clamp(0.0, 1.0))!);
  }
  return out;
}

double _toPolyline(Offset p, List<Offset> line) {
  var best = double.infinity;
  for (var i = 1; i < line.length; i++) {
    final a = line[i - 1], step = line[i] - a, square = step.distanceSquared;
    final t = square <= 0
        ? 0.0
        : (((p.dx - a.dx) * step.dx + (p.dy - a.dy) * step.dy) / square)
            .clamp(0.0, 1.0);
    best = math.min(best, (p - a - step * t).distance);
  }
  return best;
}

double _direction(List<Offset> input, List<Offset> expected) {
  List<Offset> steps(List<Offset> points) => [
        for (var i = 1; i < points.length; i++)
          (points[i] - points[i - 1]) / (points[i] - points[i - 1]).distance
      ];
  final wanted = steps(expected);
  return _average(steps(input).map(
      (a) => wanted.map((b) => a.dx * b.dx + a.dy * b.dy).reduce(math.max)));
}

double _shape(List<Offset> input, List<Offset> expected) {
  final a = _normalize(input), b = _normalize(expected);
  return [math.pi / 16, math.pi / 32, 0.0, -math.pi / 32, -math.pi / 16]
      .map((angle) {
    final cos = math.cos(angle), sin = math.sin(angle);
    return _frechet(a, [
      for (final p in b)
        Offset(cos * p.dx - sin * p.dy, sin * p.dx + cos * p.dy)
    ]);
  }).reduce(math.min);
}

List<Offset> _normalize(List<Offset> points) {
  final sampled = _resample(points),
      centre = sampled.reduce((a, b) => a + b) / _samples.toDouble();
  final moved = [for (final p in sampled) p - centre];
  final scale =
      math.sqrt((moved.first.distanceSquared + moved.last.distanceSquared) / 2);
  return scale <= 0.0001 ? moved : [for (final p in moved) p / scale];
}

double _frechet(List<Offset> a, List<Offset> b) {
  var row = <double>[];
  for (var i = 0; i < a.length; i++) {
    final above = row;
    row = [];
    for (var j = 0; j < b.length; j++) {
      final before = i == 0
          ? (j == 0 ? 0.0 : row[j - 1])
          : j == 0
              ? above[0]
              : math.min(math.min(above[j], above[j - 1]), row[j - 1]);
      row.add(math.max(before, (a[i] - b[j]).distance));
    }
  }
  return row.last;
}
