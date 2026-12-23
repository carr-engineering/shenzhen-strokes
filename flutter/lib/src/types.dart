import 'dart:typed_data';

/// One stroke, in a 1024 × 1024 box with y down.
class Stroke {
  const Stroke(
      {required this.curves,
      required this.median,
      this.isRadical = false,
      this.componentIndex});

  /// The closed outline: a start point (x, y), then cubic curves of three points each.
  final Float64List curves;

  /// The centre line in writing direction, as x, y pairs.
  final Float64List median;
  final bool isRadical;

  /// Index into [StrokeOrder.components].
  final int? componentIndex;
}

/// One direct child of a character, such as 氵 in 江; [operator] is its own layout, or null for a single shape.
class StrokeChild {
  const StrokeChild(this.label, this.operator);
  final String label;
  final String? operator;
}

/// One part of a character, with the parts it is made of in turn.
class CharacterPart {
  const CharacterPart(this.label, this.operator, this.strokes, this.children);

  /// A character; or a layout such as `⿱𭕄凶` for a group that is no character by itself; or `&…;` for the few parts
  /// Unicode lacks.
  final String label;

  /// How [children] are placed, such as ⿰, or null for a smallest part.
  final String? operator;

  /// Indexes into the whole character's strokes. Empty below a part written with more or fewer strokes here than alone.
  final List<int> strokes;
  final List<CharacterPart> children;
}

/// A character's strokes in writing order, with both groupings of them.
class StrokeOrder {
  const StrokeOrder({
    required this.character,
    required this.strokes,
    this.components = const [],
    this.operator,
    this.children = const [],
    this.childOfStroke = const [],
  });
  final String character;
  final List<Stroke> strokes;

  /// The smallest parts, down to radicals.
  final List<String> components;

  /// Layout of the direct [children], such as ⿰, or null for a single shape.
  final String? operator;
  final List<StrokeChild> children;

  /// For each stroke, its index in [children].
  final List<int> childOfStroke;
}
