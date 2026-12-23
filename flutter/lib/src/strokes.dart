import 'package:flutter/services.dart';

import 'pack.dart';
import 'types.dart';

/// The strokes of about 25,000 characters. Reads its file once, on first use, and keeps the last [keep] characters.
class HanziStrokes {
  /// The drawings that come with this package.
  HanziStrokes({AssetBundle? bundle, this.keep = 64})
      : _read = (() => _asset(bundle ?? rootBundle));

  /// Another stroke file (.hzp), such as one your app downloads. A damaged file throws a [FormatException].
  HanziStrokes.from(this._read, {this.keep = 64});

  /// Shared by every [HanziView] that is not given its own.
  static final HanziStrokes instance = HanziStrokes();

  final int keep;
  final Future<Uint8List> Function() _read;
  final Map<String, StrokeOrder> _recent = {};
  Future<StrokePack>? _opening;

  static Future<Uint8List> _asset(AssetBundle bundle) async =>
      Uint8List.sublistView(
          await bundle.load('packages/shenzhen_strokes/assets/strokes.hzp'));

  Future<StrokePack> _pack() => _opening ??= _open();
  Future<StrokePack> _open() async {
    try {
      return StrokePack(await _read());
    } catch (_) {
      _opening = null; // the next request tries again
      rethrow;
    }
  }

  /// The first character of [text], or null if there are no strokes for it.
  Future<StrokeOrder?> load(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty) return null;
    final character = String.fromCharCode(trimmed.runes.first);
    final found = _recent.remove(character) ?? (await _pack()).read(character);
    if (found != null && keep > 0) {
      _recent[character] = found;
      if (_recent.length > keep) _recent.remove(_recent.keys.first);
    }
    return found;
  }

  /// The first character of [text] taken apart level by level, down to its smallest parts, or null if there is no drawing.
  Future<CharacterPart?> parts(String text) async {
    final trimmed = text.trim();
    return trimmed.isEmpty
        ? null
        : (await _pack()).parts(String.fromCharCode(trimmed.runes.first));
  }

  Future<List<String>> characters() async => (await _pack()).characters();
}
