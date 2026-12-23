import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'types.dart';

/// Reader for stroke packs (HZP1), ported from StrokePack.kt; the format is described in strokes/tools/strokepack/FORMAT.md.
///
/// Keeps the packed bytes and builds one character per call. Throws [FormatException] for a damaged file.
class StrokePack {
  factory StrokePack(Uint8List bytes) => _guard(() => StrokePack._(bytes));

  StrokePack._(this._d) {
    if (_d.length < 32) throw const FormatException('Invalid pack length');
    if (_d[0] != 72 || _d[1] != 90 || _d[2] != 80 || _d[3] != 49) {
      throw const FormatException('Unsupported pack version');
    }
    final end = _d.length - 4;
    if (_crc32(_d, end) != ByteData.sublistView(_d).getUint32(end)) {
      throw const FormatException('Pack checksum mismatch');
    }
    final head = _Bytes(_d, 4);
    characterCount = _limit(head.uv(), 200000);
    final shared = _limit(head.uv(), 200000);
    _clusterCount = _limit(head.uv(), 1024);
    final corrections = _limit(head.uv(), 1024);
    _perBlock = _limit(head.uv(), 1024);
    _perPart = _limit(head.uv(), 1024);
    final nameCount = _limit(head.uv(), 200000),
        tableSize = head.uv(),
        directorySize = head.uv(),
        textSize = head.uv();
    if (characterCount == 0 ||
        shared == 0 ||
        _clusterCount == 0 ||
        _perBlock == 0 ||
        _perPart == 0) {
      throw const FormatException('Invalid pack counts');
    }
    var at = head.at;
    _groupOf = Uint8List.sublistView(_d, at, at + _clusterCount + 1);
    final directoryAt = at + _clusterCount + 1 + tableSize,
        bodyAt = directoryAt + directorySize + textSize;
    if (bodyAt > end) throw const FormatException('Invalid pack length');
    head.at = at + _clusterCount + 1;
    _tables = [
      for (var c = 0; c < _contexts; c++)
        _Table([for (var i = _limit(head.uv(), 4096); i > 0; i--) head.uv()])
    ];
    if (head.at != directoryAt) {
      throw const FormatException('Invalid pack tables');
    }
    final r = _Coder(_d, directoryAt, _tables);
    for (var i = 0; i < shared; i++) {
      _partSize.add(_limit(r.count(_size) + 1, _maxStrokes));
      _partLabel.add(r.count(_label));
    }
    final blocks = (characterCount / _perBlock).ceil();
    for (var i = 0, last = 0; i < blocks; i++) {
      _firstOf.add(last += r.count(_start));
    }
    // Names longer than one character are listed at the end of the directory.
    final long = utf8
        .decode(Uint8List.sublistView(_d, directoryAt + directorySize, bodyAt))
        .split('\n');
    var named = 0;
    for (var i = 0, last = 0; i < nameCount; i++) {
      last += r.number(_glyph);
      _names.add(last == 0 ? long[named++] : String.fromCharCode(last));
    }
    // What is left: a layout with a dot for each part, then the characters built that way.
    for (final line in long.skip(named)) {
      final layout = RegExp('^[.⿰-⿽]+').stringMatch(line);
      if (layout == null) continue;
      if (!_isLayout(layout)) {
        throw const FormatException('Invalid pack layouts');
      }
      for (final cp in line.substring(layout.length).runes) {
        _layouts[String.fromCharCode(cp)] = layout;
      }
    }
    final sizes = [
      for (final n in [
        blocks,
        (shared / _perPart).ceil(),
        _clusterCount + corrections
      ])
        [for (var i = 0; i < n; i++) r.count(_bytes)]
    ];
    r.finish(directoryAt + directorySize);
    at = bodyAt;
    List<int> offsets(List<int> row) =>
        [at, for (final size in row) at += size];
    _modelAt = offsets(sizes[2]);
    _partAt = offsets(sizes[1]);
    _blockAt = offsets(sizes[0]);
    if (at != end) throw const FormatException('Pack length mismatch');
    _clusters = List.filled(_clusterCount + corrections, null);
  }

  final Uint8List _d;
  late final int characterCount, _clusterCount, _perBlock, _perPart;
  late final Uint8List _groupOf;
  late final List<_Table> _tables;
  late final List<int> _modelAt, _partAt, _blockAt;
  late final List<_Cluster?> _clusters;
  final List<int> _partSize = [], _partLabel = [], _firstOf = [];
  final List<String> _names = [];
  final Map<String, String> _layouts = {};

  /// All characters in code-point order. Reads every recipe, which takes a moment.
  List<String> characters() => _guard(() {
        final out = <String>[];
        for (var b = 0; b < _firstOf.length; b++) {
          _scan(b, -1, (cp) => out.add(String.fromCharCode(cp)));
        }
        return out;
      });

  /// The character with its strokes, or null if the pack lacks it.
  StrokeOrder? read(String character) => _guard(() => _build(character));

  /// The character taken apart level by level, down to its smallest parts, or null if the pack lacks it.
  CharacterPart? parts(String character) => _guard(() {
        final recipe = _find(character)?.recipe;
        if (recipe == null) return null;
        _budget = _maxParts;
        return _divide(character,
            [for (var i = 0; i < recipe.owner.length; i++) i], recipe, 0);
      });

  int _budget = 0;

  CharacterPart _divide(
      String label, List<int> strokes, _Recipe? recipe, int depth) {
    if (_budget-- <= 0 || depth >= _maxDepth) {
      throw const FormatException('Corrupt pack: too many parts');
    }
    if (recipe == null || recipe.children.length < 2) {
      return CharacterPart(label, null, strokes, const []);
    }
    final fits = strokes.length == recipe.childOf.length;
    final children = [
      for (var q = 0; q < recipe.children.length; q++)
        _divide(
            recipe.children[q].label,
            [
              if (fits)
                for (var i = 0; i < strokes.length; i++)
                  if (recipe.childOf[i] == q) strokes[i]
            ],
            _find(recipe.children[q].label)?.recipe,
            depth + 1)
    ];
    final layout = _layouts[label];
    if (layout == null) {
      return CharacterPart(label, _operator(recipe.op), strokes, children);
    }
    var at = 0, next = 0;
    CharacterPart group() {
      final op = layout[at++];
      if (op == '.') return children[next++];
      final inside = [for (var i = _arity(op); i > 0; i--) group()];
      return CharacterPart(op + inside.map((p) => p.label).join(), op,
          [for (final p in inside) ...p.strokes]..sort(), inside);
    }

    final whole = group();
    if (next != children.length) {
      throw const FormatException('Corrupt pack: layout does not fit');
    }
    return CharacterPart(label, whole.operator, strokes, whole.children);
  }

  _Found? _find(String character) {
    final runes = character.runes;
    if (runes.length != 1) return null;
    final cp = runes.first;
    var low = 0, high = _firstOf.length - 1;
    while (low < high) {
      final mid = (low + high + 1) >> 1;
      if (_firstOf[mid] <= cp) {
        low = mid;
      } else {
        high = mid - 1;
      }
    }
    return _scan(low, cp, null);
  }

  StrokeOrder? _build(String character) {
    final found = _find(character);
    if (found == null) return null;
    final recipe = found.recipe;
    // Parts of its own follow the recipes in the order they are listed, so all up to the last are read.
    final lastOwn = recipe.parts.map((p) => p.own).reduce(math.max);
    final own = [
      for (var k = 0; k <= lastOwn; k++)
        _strokes(found.reader, found.ownSizes[k])
    ];
    final placed = [
      for (final p in recipe.parts)
        p.own >= 0 ? own[p.own] : _place(_shared(p.ref), p.box, p.weights)
    ];
    final next = List.filled(placed.length, 0);
    return StrokeOrder(
      character: character,
      strokes: [
        for (var i = 0; i < recipe.owner.length; i++)
          _stroke(placed[recipe.owner[i]][next[recipe.owner[i]]++],
              recipe.radical[i], recipe.owner[i]),
      ],
      components: [for (final p in recipe.parts) _names[p.label]],
      operator: _operator(recipe.op),
      children: recipe.children,
      childOfStroke: recipe.childOf,
    );
  }

  Stroke _stroke(Float64List v, bool radical, int part) => Stroke(
        curves: _outline(v),
        median: Float64List.fromList([
          for (var k = 2 * _sides; k < 2 * _points; k++)
            k.isOdd ? _yBase - v[k] : v[k]
        ]),
        isRadical: radical,
        componentIndex: part,
      );

  // ---- recipes

  _Found? _scan(int block, int wanted, void Function(int cp)? seen) {
    final r = _Coder(_d, _blockAt[block], _tables), ownSizes = <int>[];
    var before = const <int>[], cp = _firstOf[block];
    _Recipe? hit;
    final n = math.min(_perBlock, characterCount - block * _perBlock);
    for (var i = 0; i < n; i++) {
      if (i > 0) cp += r.count(_gap) + 1;
      final recipe = _recipe(r, before, ownSizes);
      before = [for (final p in recipe.parts) p.ref];
      if (cp == wanted) hit = recipe;
      seen?.call(cp);
    }
    return hit == null ? null : _Found(hit, r, ownSizes);
  }

  _Recipe _recipe(_Coder r, List<int> before, List<int> ownSizes) {
    final n = _limit(r.count(_parts) + 1, _maxStrokes),
        op = r.symbol(_op),
        parts = <_PartUse>[];
    for (var k = 0; k < n; k++) {
      final t = r.symbol(_ref);
      if (t == 0) {
        final size = _limit(r.count(_solo) + 1, _maxStrokes);
        parts.add(_PartUse(ownSizes.length, -1, size, r.count(_label)));
        ownSizes.add(size);
        continue;
      }
      final ref = t == 1 || t == 3 ? before[k] : r.count(_rank),
          size = _partSize[ref];
      final label = t > 2 ? r.count(_label) : _partLabel[ref];
      final box = [for (var i = 0; i < 4; i++) r.number(_box + i)];
      var last = 0;
      final weights = [
        for (var i = 0; i < size; i++)
          last = r.number(_weights + last.clamp(-2, 2) + 2)
      ];
      parts.add(_PartUse(-1, ref, size, label, box, weights));
    }
    final total = _limit(parts.fold(0, (sum, p) => sum + p.size), _maxStrokes);
    final owner = r.symbol(_mixed) == 1
        ? [for (var i = 0; i < total; i++) r.symbol(_owner)]
        : [
            for (var k = 0; k < n; k++)
              for (var i = 0; i < parts[k].size; i++) k
          ];
    final rad = r.count(_radical);
    final radical = [
      for (final k in owner) rad == 1 ? r.raw(1) == 1 : k == rad - 2
    ];
    final kids = r.count(_kids),
        plain = kids.isEven,
        childCount = _limit((kids >> 1) + 1, _maxStrokes);
    final of = [
      for (var i = 0; i < (plain ? n : total); i++)
        childCount == 1 ? 0 : r.symbol(_kid)
    ];
    final children = <StrokeChild>[];
    for (var q = 0; q < childCount; q++) {
      final o = r.symbol(_kidOp), at = of.indexOf(q);
      final label = r.symbol(_named) == 1
          ? parts[plain ? at : owner[at]].label
          : r.count(_label);
      children.add(StrokeChild(_names[label], _operator(o)));
    }
    return _Recipe(op, parts, owner, radical, children,
        plain ? [for (final k in owner) of[k]] : of);
  }

  // ---- shapes: 32 points along each side of a stroke, tips shared, then 8 along its centre; x, y pairs, y up

  _Cluster _cluster(int j) {
    final known = _clusters[j];
    if (known != null) return known;
    final r = _Coder(_d, _modelAt[j], _tables);
    final n = _limit(r.count(_shift), 64), mean = r.running(_mean, 0.5);
    final guess = j >= _clusterCount
        ? const <double>[]
        : [
            for (var i = 0; i < 30; i++)
              r.number(_guess) * (i % 15 == 0 ? 0.25 : 1 / 512)
          ];
    final classes = <int>[], directions = <Float64List>[];
    for (var i = 0; i < n; i++) {
      final shift = _limit(r.count(_shift), 30);
      classes.add(_amount + _limit(r.count(_class), _next - _amount - 1));
      directions.add(r.running(_basis, 1 / (1 << shift)));
    }
    r.finish(_modelAt[j + 1]);
    return _clusters[j] = _Cluster(mean, guess, directions, classes);
  }

  List<Float64List> _shared(int ref) {
    final first = ref - ref % _perPart,
        r = _Coder(_d, _partAt[first ~/ _perPart], _tables);
    for (var k = first; k < ref; k++) {
      _strokes(r, _partSize[k]);
    }
    return _strokes(r, _partSize[ref]);
  }

  List<Float64List> _strokes(_Coder r, int n) {
    final out = <Float64List>[];
    var before = _clusterCount;
    Float64List? prev;
    for (var i = 0; i < n; i++) {
      final j = r.symbol(_groupOf[before]);
      before = j;
      final c = _cluster(j), v = Float64List.fromList(c.mean);
      c.addTo(v, r);
      for (var more = r.symbol(_more); more > 0; more--) {
        final extra = _cluster(_clusterCount + r.symbol(_fine));
        for (var k = 0; k < v.length; k++) {
          v[k] += extra.mean[k];
        }
        extra.addTo(v, r);
      }
      final start = prev == null ? _first : _next,
          zx = r.number(start),
          zy = r.number(start + 1);
      var x = 512.0, y = 388.0;
      if (prev != null) {
        final f = _features(prev, v);
        x = 0;
        y = 0;
        for (var k = 0; k < 15; k++) {
          x += c.guess[k] * f[k];
          y += c.guess[15 + k] * f[k];
        }
      }
      x += zx * _step;
      y += zy * _step;
      for (var k = 0; k < _points; k++) {
        v[2 * k] += x;
        v[2 * k + 1] += y;
      }
      prev = Float64List.fromList(v);
      final moves = r.count(_moves);
      if (moves == _whole) {
        for (var k = 0, a = 0, b = 0; k < _points; k++) {
          a += r.number(_exact);
          b += r.number(_exact);
          v[2 * k] += a * _step;
          v[2 * k + 1] += b * _step;
        }
      } else {
        for (var m = 0; m < moves; m++) {
          final at = r.raw(6),
              dx = r.number(_bump) * _step,
              dy = r.number(_bump) * _step;
          for (var o = -2; o <= 2; o++) {
            final k = _ringPoint((at + o + _ring) % _ring);
            v[2 * k] += _kernel[o + 2] * dx;
            v[2 * k + 1] += _kernel[o + 2] * dy;
          }
        }
      }
      _calm(v);
      out.add(v);
    }
    return out;
  }
}

/// Every way a damaged file can fail comes out as a [FormatException].
T _guard<T>(T Function() work) {
  try {
    return work();
  } on RangeError catch (e) {
    throw FormatException('Corrupt pack: $e');
  } on ArgumentError catch (e) {
    throw FormatException('Corrupt pack: $e');
  }
}

class _PartUse {
  const _PartUse(this.own, this.ref, this.size, this.label,
      [this.box = const [], this.weights = const []]);
  final int own, ref, size, label;
  final List<int> box, weights;
}

class _Recipe {
  const _Recipe(this.op, this.parts, this.owner, this.radical, this.children,
      this.childOf);
  final int op;
  final List<_PartUse> parts;
  final List<int> owner, childOf;
  final List<bool> radical;
  final List<StrokeChild> children;
}

class _Found {
  const _Found(this.recipe, this.reader, this.ownSizes);
  final _Recipe recipe;
  final _Coder reader;
  final List<int> ownSizes;
}

class _Cluster {
  const _Cluster(this.mean, this.guess, this.directions, this.classes);
  final Float64List mean;
  final List<double> guess;
  final List<Float64List> directions;
  final List<int> classes;

  void addTo(Float64List v, _Coder r) {
    for (var d = 0; d < directions.length; d++) {
      final q = r.number(classes[d]), direction = directions[d];
      if (q == 0) continue;
      for (var k = 0; k < v.length; k++) {
        v[k] += q * direction[k];
      }
    }
  }
}

const _yBase = 900.0,
    _side = 32,
    _sides = 64,
    _points = 72,
    _ring = 62,
    _step = 2.0,
    _whole = 3;
const _operators = ' ⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽';
const _kernel = [0.2, 0.7, 1.0, 0.7, 0.2];

/// Outline order: down one side, back up the other; both tips belong to the first side.
int _ringPoint(int i) => i < _side ? i : _sides - 2 - (i - _side);

// Table numbers, in the order the pack stores them.
const _amount = 8,
    _next = 38,
    _first = 40,
    _moves = 42,
    _bump = 43,
    _exact = 44,
    _more = 45,
    _fine = 46,
    _basis = 47,
    _mean = 48,
    _shift = 49;
const _class = 50,
    _guess = 51,
    _size = 52,
    _bytes = 53,
    _label = 54,
    _start = 55,
    _glyph = 56,
    _gap = 57,
    _parts = 58,
    _op = 59,
    _ref = 60,
    _rank = 61;
const _box = 62,
    _weights = 66,
    _solo = 71,
    _mixed = 72,
    _owner = 73,
    _radical = 74,
    _kids = 75,
    _kid = 76,
    _kidOp = 77,
    _named = 78,
    _contexts = 79;

/// No real character comes near this; it keeps a hostile file from asking for huge lists.
const _maxStrokes = 255;

/// No character has more than 8 levels or 26 parts.
const _maxDepth = 32, _maxParts = 2048;

int _arity(String op) => op == '⿲' || op == '⿳' ? 3 : 2;

/// Exactly one whole layout, and no longer than a real one could be.
bool _isLayout(String text) {
  var open = 1;
  for (var i = 0; i < text.length; i++) {
    open += text[i] == '.' ? -1 : _arity(text[i]) - 1;
    if (open == 0) return i == text.length - 1 && i < 64;
  }
  return false;
}

int _limit(int value, int most) => value > most
    ? throw const FormatException('Corrupt pack: value out of range')
    : value;

String? _operator(int i) => i == 0 ? null : _operators[i];
double _length(double x, double y) => math.sqrt(x * x + y * y);

List<double> _features(Float64List prev, Float64List cur) {
  final f = List.filled(15, 1.0);
  for (var d = 0; d < 2; d++) {
    var a = double.infinity, b = -a, u = a, w = -a;
    for (var k = 0; k < _sides; k++) {
      final p = prev[2 * k + d], q = cur[2 * k + d];
      if (p < a) a = p;
      if (p > b) b = p;
      if (q < u) u = q;
      if (q > w) w = q;
    }
    const tip = 2 * (_side - 1);
    f[1 + d] = (a + b) / 2;
    f[3 + d] = b - a;
    f[5 + d] = prev[d];
    f[7 + d] = prev[tip + d];
    f[9 + d] = w - u;
    f[11 + d] = cur[d];
    f[13 + d] = cur[tip + d];
  }
  return f;
}

/// Takes the ripple of rounding out of an edge, only where it runs evenly, so corners and tips stay.
void _calm(Float64List v) {
  const n = _ring;
  var x = [for (var i = 0; i < n; i++) v[2 * _ringPoint(i)]],
      y = [for (var i = 0; i < n; i++) v[2 * _ringPoint(i) + 1]];
  for (var pass = 0; pass < 2; pass++) {
    final len = [
      for (var i = 0; i < n; i++)
        _length(x[(i + 1) % n] - x[i], y[(i + 1) % n] - y[i])
    ];
    final gentle = [
      for (var i = 0; i < n; i++)
        (x[i] - x[(i + n - 1) % n]) * (x[(i + 1) % n] - x[i]) +
                (y[i] - y[(i + n - 1) % n]) * (y[(i + 1) % n] - y[i]) >
            0.9 * len[i] * len[(i + n - 1) % n],
    ];
    final nx = [...x], ny = [...y];
    for (var i = 0; i < n; i++) {
      final g = (i + n - 2) % n,
          h = (i + n - 1) % n,
          j = (i + 1) % n,
          k = (i + 2) % n;
      if (!gentle[h] || !gentle[i] || !gentle[j]) continue;
      final near = [len[g], len[h], len[i], len[j]];
      if (near.reduce(math.max) >= 2 * near.reduce(math.min)) continue;
      nx[i] = (10 * x[i] + 4 * (x[h] + x[j]) - x[g] - x[k]) / 16;
      ny[i] = (10 * y[i] + 4 * (y[h] + y[j]) - y[g] - y[k]) / 16;
    }
    x = nx;
    y = ny;
  }
  for (var i = 0; i < n; i++) {
    v[2 * _ringPoint(i)] = x[i];
    v[2 * _ringPoint(i) + 1] = y[i];
  }
  for (var d = 0; d < 2; d++) {
    v[2 * _side + d] = v[d];
    v[2 * (_sides - 1) + d] = v[2 * (_side - 1) + d];
  }
}

/// Fits a shared part into its box and gives each stroke its weight.
List<Float64List> _place(
    List<Float64List> strokes, List<int> box, List<int> weights) {
  final s = [0.0, 0.0], t = [0.0, 0.0];
  for (var d = 0; d < 2; d++) {
    var a = double.infinity, b = -a;
    for (final v in strokes) {
      for (var k = 0; k < _sides; k++) {
        final p = v[2 * k + d];
        if (p < a) a = p;
        if (p > b) b = p;
      }
    }
    final mid = (a + b) / 2;
    s[d] = 1 + box[2 * d + 1] * 3 / math.max(b - a, 1);
    t[d] = mid + box[2 * d] * 2 - mid * s[d];
  }
  final placed = <Float64List>[];
  for (var i = 0; i < strokes.length; i++) {
    final out = Float64List.fromList(strokes[i]);
    for (var k = 0; k < out.length; k++) {
      out[k] *= s[k & 1];
    }
    if (weights[i] != 0) {
      final f = math.exp(weights[i] * 0.08);
      for (var k = 0; k < _sides; k++) {
        final px = out[2 * k], py = out[2 * k + 1];
        var best = double.infinity, nx = px, ny = py;
        for (var m = _sides; m < _points - 1; m++) {
          final ax = out[2 * m],
              ay = out[2 * m + 1],
              dx = out[2 * m + 2] - ax,
              dy = out[2 * m + 3] - ay;
          final u = (((px - ax) * dx + (py - ay) * dy) /
                  math.max(dx * dx + dy * dy, 1e-6))
              .clamp(0.0, 1.0);
          final qx = ax + u * dx,
              qy = ay + u * dy,
              e = (qx - px) * (qx - px) + (qy - py) * (qy - py);
          if (e < best) {
            best = e;
            nx = qx;
            ny = qy;
          }
        }
        out[2 * k] = nx + (px - nx) * f;
        out[2 * k + 1] = ny + (py - ny) * f;
      }
    }
    for (var k = 0; k < out.length; k++) {
      out[k] += t[k & 1];
    }
    placed.add(out);
  }
  return placed;
}

/// A smooth outline through the points that keeps corners and leaves out points the curve passes through anyway.
Float64List _outline(Float64List v) {
  const n = _ring;
  final x = [for (var i = 0; i < n; i++) v[2 * _ringPoint(i)]],
      y = [for (var i = 0; i < n; i++) v[2 * _ringPoint(i) + 1]];
  final len = [
    for (var i = 0; i < n; i++)
      _length(x[(i + 1) % n] - x[i], y[(i + 1) % n] - y[i])
  ];
  final tx = <double>[], ty = <double>[], sharp = <bool>[];
  for (var i = 0; i < n; i++) {
    final h = (i + n - 1) % n, j = (i + 1) % n;
    final ax = x[i] - x[h],
        ay = y[i] - y[h],
        bx = x[j] - x[i],
        by = y[j] - y[i];
    sharp.add(ax * bx + ay * by < 0.5 * len[i] * len[h]);
    final a = len[i] / math.max(len[h], 1e-6),
        b = len[h] / math.max(len[i], 1e-6);
    final ux = ax * a + bx * b,
        uy = ay * a + by * b,
        l = math.max(_length(ux, uy), 1e-9);
    tx.add(ux / l);
    ty.add(uy / l);
  }
  final c = Float64List(4);
  void hands(int a, int b) {
    final dx = (x[b] - x[a]) / 3,
        dy = (y[b] - y[a]) / 3,
        third = _length(dx, dy);
    c[0] = x[a] + (sharp[a] ? dx : tx[a] * third);
    c[1] = y[a] + (sharp[a] ? dy : ty[a] * third);
    c[2] = x[b] - (sharp[b] ? dx : tx[b] * third);
    c[3] = y[b] - (sharp[b] ? dy : ty[b] * third);
  }

  bool spare(int a, int b) {
    var whole = 0.0;
    for (var i = a; i != b;) {
      whole += len[i];
      i = (i + 1) % n;
      if (i != b && sharp[i]) return false;
    }
    hands(a, b);
    var at = len[a];
    for (var i = (a + 1) % n; i != b; i = (i + 1) % n) {
      final u = at / math.max(whole, 1e-9),
          w = 1 - u,
          p = w * w * w,
          q = 3 * w * w * u,
          r = 3 * w * u * u,
          s = u * u * u;
      final ex = p * x[a] + q * c[0] + r * c[2] + s * x[b] - x[i],
          ey = p * y[a] + q * c[1] + r * c[3] + s * y[b] - y[i];
      if (ex * ex + ey * ey > 0.25) return false;
      at += len[i];
    }
    return true;
  }

  var keep = [for (var i = 0; i < n; i++) i];
  for (var pass = 0; pass < 3; pass++) {
    final out = [keep[0]];
    for (var k = 1; k < keep.length;) {
      final after = keep[(k + 1) % keep.length];
      if (keep.length > 8 && spare(out.last, after)) {
        if (k + 1 < keep.length) out.add(after);
        k += 2;
      } else {
        out.add(keep[k++]);
      }
    }
    keep = out;
  }
  final out = Float64List(2 + 6 * keep.length);
  out[0] = x[keep[0]];
  out[1] = _yBase - y[keep[0]];
  for (var k = 0; k < keep.length; k++) {
    final b = keep[(k + 1) % keep.length], o = 2 + 6 * k;
    hands(keep[k], b);
    out[o] = c[0];
    out[o + 1] = _yBase - c[1];
    out[o + 2] = c[2];
    out[o + 3] = _yBase - c[3];
    out[o + 4] = x[b];
    out[o + 5] = _yBase - y[b];
  }
  return out;
}

// ---- entropy decoding: static rANS with 12-bit tables; the state stays under 2^31, so it also works compiled to JavaScript

class _Table {
  _Table(List<int> frequencies) : start = Uint16List(frequencies.length + 1) {
    var sum = 0;
    for (var i = 0; i < frequencies.length; i++) {
      sum += frequencies[i];
      if (sum > 4096) break;
      start[i + 1] = sum;
    }
    if (sum != 4096) throw const FormatException('Invalid table');
  }
  final Uint16List start;

  int symbol(int slot) {
    var low = 0, high = start.length - 2;
    while (low < high) {
      final mid = (low + high + 1) >> 1;
      if (start[mid] <= slot) {
        low = mid;
      } else {
        high = mid - 1;
      }
    }
    return low;
  }
}

class _Coder {
  _Coder(this._d, this._at, this._tables) {
    for (var i = 0; i < 4; i++) {
      _x = (_x << 8) | _d[_at++];
    }
    if (_x >= 1 << 31) throw const FormatException('Corrupt pack block');
  }
  static const _low = 1 << 23;
  final Uint8List _d;
  final List<_Table> _tables;
  int _at, _x = 0;

  void _fill() {
    while (_x < _low) {
      _x = (_x << 8) | _d[_at++];
    }
  }

  int symbol(int context) {
    final t = _tables[context],
        slot = _x & 4095,
        s = t.symbol(slot),
        from = t.start[s];
    _x = (t.start[s + 1] - from) * (_x >> 12) + slot - from;
    _fill();
    return s;
  }

  int raw(int bits) {
    if (bits > 12) {
      final low = raw(12);
      return (raw(bits - 12) << 12) | low;
    }
    final v = _x & ((1 << bits) - 1);
    _x >>= bits;
    _fill();
    return v;
  }

  int _wide(int bucket) {
    var bits = 1, base = 0;
    for (var k = 0; k < bucket; k++) {
      base += 1 << bits;
      bits = 1 + ((k + 1) >> 1);
      if (bits > 24) throw const FormatException('Invalid number');
    }
    return base + raw(bits);
  }

  int number(int context) {
    final t = symbol(context);
    if (t < 15) return t.isOdd ? -(t + 1) ~/ 2 : t ~/ 2;
    final v = 8 + _wide((t - 15) >> 1);
    return (t - 15).isOdd ? -v : v;
  }

  int count(int context) {
    final t = symbol(context);
    return t < 12 ? t : 12 + _wide(t - 12);
  }

  /// x, y pairs stored as steps from the pair before.
  Float64List running(int context, double scale) {
    final out = Float64List(_points * 2);
    for (var i = 0, a = 0, b = 0; i < out.length; i += 2) {
      out[i] = (a += number(context)) * scale;
      out[i + 1] = (b += number(context)) * scale;
    }
    return out;
  }

  /// The state must return to where the writer began: catches any misread.
  void finish(int end) {
    if (_x != _low || _at != end) {
      throw const FormatException('Corrupt pack block');
    }
  }
}

class _Bytes {
  _Bytes(this._d, this.at);
  final Uint8List _d;
  int at;
  int uv() {
    for (var v = 0, shift = 0; shift < 28; shift += 7) {
      final b = _d[at++];
      v |= (b & 127) << shift;
      if (b < 128) return v;
    }
    throw const FormatException('Number too long');
  }
}

int _crc32(Uint8List d, int end) {
  final table = Uint32List(256);
  for (var i = 0; i < 256; i++) {
    var c = i;
    for (var k = 0; k < 8; k++) {
      c = c.isOdd ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
    }
    table[i] = c;
  }
  var crc = 0xffffffff;
  for (var i = 0; i < end; i++) {
    crc = (crc >>> 8) ^ table[(crc ^ d[i]) & 255];
  }
  return crc ^ 0xffffffff;
}
