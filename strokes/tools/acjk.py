"""Parser and radical-unit cutter for AnimCJK "acjk" decompositions.

Grammar (animCJK README, "Decomposition system"):
  item      := IDC children | label marks body
  label     := one character, optionally "X~Y" (similar mark: Y is the graphical form)
  marks     := "."? (":" letter? | "::")?
  body      := count | IDC children | (after ":") item      ; count = stroke count, item = sub-part
  children  := `arity` distinct items; parts of an already-open split component do not count,
               and continuations of open splits that directly follow are absorbed.
"::" (overlap): the next item's strokes are shared with this component.
"""
from __future__ import annotations

from dataclasses import dataclass, field

IDC_ARITY = {c: 2 for c in "⿰⿱⿴⿵⿶⿷⿸⿹⿺⿻"} | {"⿲": 3, "⿳": 3}


@dataclass(eq=False)
class Node:
    label: str | None = None          # None: an unnamed component (starts with an IDC)
    alt: str | None = None            # first character of a "X~Y" similar pair
    radical: bool = False
    split: str | None = None          # split key (label + letter) when this is one part of a split component
    shares: "Node | None" = None      # overlap: strokes also belong to this component
    count: int | None = None          # stroke count when not decomposed
    children: list["Node"] = field(default_factory=list)
    idc: str | None = None

    def identity(self):
        return self.split or id(self)


class ParseError(ValueError):
    pass


class _P:
    def __init__(self, s: str):
        self.s, self.i, self.open = s, 0, set()

    def peek(self, k=0):
        return self.s[self.i + k] if self.i + k < len(self.s) else ""

    def take(self):
        c = self.peek()
        if not c:
            raise ParseError(f"unexpected end in {self.s!r}")
        self.i += 1
        return c

    def number(self):
        start = self.i
        while self.peek().isdigit():
            self.i += 1
        if start == self.i:
            raise ParseError(f"expected stroke count at {self.i} in {self.s!r}")
        return int(self.s[start:self.i])

    def item(self) -> Node:
        if self.peek() in IDC_ARITY:
            n = Node()
            self.children(n)
            return n
        n = Node(label=self.take())
        if self.peek() == "~":
            self.take()
            n.alt, n.label = n.label, self.take()
        if self.peek() == ".":
            self.take(); n.radical = True
        if self.s.startswith("::", self.i):
            self.i += 2
            other = self.item()          # e.g. 𠀉::彐:1 → 彐's part, shared with 𠀉
            other.shares = n
            return other
        if self.peek() == ":":
            self.take()
            letter = self.take() if self.peek().isascii() and self.peek().isalpha() else ""
            n.split = n.label + letter
        c = self.peek()
        if c.isdigit():
            n.count = self.number()
        elif c in IDC_ARITY:
            self.children(n)
        elif n.split and c:
            n.children = [self.item()]   # split part given as a sub-decomposition (廿:一.1)
        else:
            raise ParseError(f"no body for {n.label!r} at {self.i} in {self.s!r}")
        return n

    def continues_open_split(self, opened):
        """Next item is a further part of a split component opened inside this subtree."""
        j, s = self.i, self.s
        if j >= len(s) or s[j] in IDC_ARITY or s[j].isdigit():
            return False
        label = s[j]; j += 1
        if j < len(s) and s[j] == "~":
            label = s[j + 1] if j + 1 < len(s) else ""; j += 2
        if j < len(s) and s[j] == ".":
            j += 1
        if s.startswith("::", j):
            return label in opened  # overlap part of a component opened here
        if j < len(s) and s[j] == ":":
            letter = s[j + 1] if j + 1 < len(s) and s[j + 1].isascii() and s[j + 1].isalpha() else ""
            return label + letter in opened
        return False

    def children(self, n: Node):
        n.idc = self.take()
        need, got, local = IDC_ARITY[n.idc], 0, set()
        before = set(self.open)
        while got < need:
            child = self.item()
            n.children.append(child)
            if child.split and child.split in local:
                continue                   # a further part of a split already among these children
            if child.split:
                local.add(child.split); self.open.add(child.split)
            got += 1
        while self.continues_open_split(self.open - before):
            n.children.append(self.item())


def parse(acjk: str) -> Node:
    p = _P(acjk)
    root = p.item()
    if p.i != len(acjk):
        raise ParseError(f"trailing text {acjk[p.i:]!r} in {acjk!r}")
    return root


def strokes(root: Node):
    """[(chain of nodes outer→inner, excluding root)] — one entry per stroke, in stroke order.
    A stroke shared by two components ("::") belongs to the later one only."""
    out = []

    def walk(n: Node, chain):
        here = chain + [n] if n is not root else chain
        if n.count is not None:
            out.extend([here] * n.count)
        for c in n.children:
            walk(c, here)

    walk(root, [])
    return out


def total(root: Node) -> int:
    return len(strokes(root))


def walk_nodes(n: Node):
    yield n
    for c in n.children:
        yield from walk_nodes(c)


def display_label(n: Node) -> str:
    """The component's character, or an IDS built from its parts when it has none (⿱一丨)."""
    if n.label:
        return n.label
    return (n.idc or "") + "".join(display_label(c) for c in n.children if not c.split or c.label)


def radical_units(root: Node, radical_forms: set[str], one_stroke) -> list[tuple[str, list[int]]]:
    """Cut a character into the pieces its strokes are coloured by ("AnimCJK depth", MED-063).

    * The whole character is one piece when it is itself a radical.
    * The radical is isolated as one piece and never split, unless it is a single stroke
      (一 丨 丶 丿 乙 亅 ...), which stays inside its component (丢 = 丿+去, not 丿+十+一+厶).
    * Every other component is kept whole at the depth AnimCJK gives it; a component is only
      opened when it contains the radical.
    * Loose strokes left beside the radical inside such a component form one piece, labelled by
      that component (今 = 𠆢 + rest of 亽 + ㇇).

    Returns [(label, [stroke indexes])] ordered by first stroke; every stroke is in one piece.
    """
    chains = strokes(root)
    if root.radical or (root.label and root.label in radical_forms):
        return [(root.label, list(range(len(chains))))]

    def active(m: Node) -> bool:
        return m.radical and not one_stroke(m.label or "")

    contains_radical = {}
    for chain in chains:
        for k, node in enumerate(chain):
            if any(active(m) for m in chain[k + 1:]):
                contains_radical[node.identity()] = True
    groups: dict[tuple, tuple[str, list[int]]] = {}
    for i, chain in enumerate(chains):
        pick = next((m for m in chain if active(m) or not contains_radical.get(m.identity())), chain[-1])
        k = chain.index(pick)
        parent = next((m for m in reversed(chain[:k]) if m.label and contains_radical.get(m.identity())), None)
        loose = pick.label is None or one_stroke(pick.label) or pick.count == 1
        if not active(pick) and parent is not None and loose:
            key, label = ("rest", parent.identity()), parent.label
        else:
            key, label = ("piece", pick.identity()), display_label(pick)
        groups.setdefault(key, (label, []))[1].append(i)
    return sorted(groups.values(), key=lambda g: g[1][0])


def radical_strokes(root: Node) -> list[int]:
    """Strokes AnimCJK marks as the character's radical (all strokes when the character is one)."""
    chains = strokes(root)
    if root.radical:
        return list(range(len(chains)))
    return [i for i, chain in enumerate(chains) if any(m.radical for m in chain)]
