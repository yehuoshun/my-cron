"""极简 HTML 树与 CSS 选择器（只用标准库，替代 beautifulsoup4）。

支持的选择器：标签、`.class`、`#id`、复合（如 `section.board`）、
后代（空格）、子代（`>`）与逗号分组；不支持属性选择器与伪类，遇到时报错。
文本提取口径与 bs4 的 `node.get_text("\n")` 一致：跳过 script/style/noscript/template，
文本节点按出现顺序用换行连接。
"""

from __future__ import annotations

from html.parser import HTMLParser
import re

_TAG_RE = re.compile(r"^[a-z][a-z0-9-]*$")

VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})
DOCUMENT_TAG = "#document"


class SelectorError(ValueError):
    """CSS 选择器语法不支持或写错。"""


class Node:
    """元素节点（tag 非 None）或文本节点（tag 为 None）。"""

    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag=None, attrs=None, text="", parent=None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[Node] = []
        self.parent = parent
        self.text = text


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node(DOCUMENT_TAG)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(Node(text=data, parent=self.stack[-1]))


def parse(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html or "")
    builder.close()
    return builder.root


def _walk(node: Node):
    if node.tag in SKIP_TAGS:
        return
    if node.tag is not None and node.tag != DOCUMENT_TAG:
        yield node
    for child in node.children:
        yield from _walk(child)


def find_body(root: Node) -> Node:
    for node in _walk(root):
        if node.tag == "body":
            return node
    return root


def _collect_text(node: Node, parts: list[str]) -> None:
    if node.tag is None:
        parts.append(node.text)
        return
    if node.tag in SKIP_TAGS:
        return
    for child in node.children:
        _collect_text(child, parts)


def text_of(node: Node) -> str:
    parts: list[str] = []
    _collect_text(node, parts)
    return "\n".join(parts)


def _parse_compound(token: str):
    tag = None
    classes: list[str] = []
    ids: list[str] = []
    index = 0
    length = len(token)
    if token.startswith("*"):
        tag = "*"
        index = 1
    else:
        end = index
        while end < length and token[end] not in ".#":
            end += 1
        if end > index:
            tag = token[index:end].lower()
            if not _TAG_RE.match(tag):
                raise SelectorError(f"不支持的 CSS 选择器片段: {token!r}")
            index = end
    while index < length:
        mark = token[index]
        if mark not in ".#":
            raise SelectorError(f"不支持的 CSS 选择器片段: {token!r}")
        end = index + 1
        while end < length and token[end] not in ".#":
            end += 1
        name = token[index + 1 : end]
        if not name:
            raise SelectorError(f"CSS 选择器片段缺少名称: {token!r}")
        (classes if mark == "." else ids).append(name)
        index = end
    if tag is None and not classes and not ids:
        raise SelectorError(f"空的 CSS 选择器片段: {token!r}")
    return tag, tuple(classes), tuple(ids)


def _parse_selector(selector: str):
    groups = []
    for raw in selector.split(","):
        part = raw.strip()
        if not part:
            raise SelectorError(f"CSS 选择器含空分组: {selector!r}")
        tokens = part.replace(">", " > ").split()
        sequence = []
        pending = None
        for token in tokens:
            if token == ">":
                if not sequence or pending == ">":
                    raise SelectorError(f"CSS 选择器里的 > 位置不对: {selector!r}")
                pending = ">"
                continue
            combinator = " " if sequence else None
            if pending == ">":
                combinator = ">"
                pending = None
            sequence.append((combinator, _parse_compound(token)))
        if pending == ">" or not sequence:
            raise SelectorError(f"CSS 选择器不完整: {selector!r}")
        groups.append(sequence)
    return groups


def _matches(node: Node, compound) -> bool:
    if node.tag is None or node.tag == DOCUMENT_TAG:
        return False
    tag, classes, ids = compound
    if tag not in (None, "*") and node.tag != tag:
        return False
    if classes:
        node_classes = node.attrs.get("class", "").split()
        if any(name not in node_classes for name in classes):
            return False
    if ids:
        node_id = node.attrs.get("id", "")
        if any(name != node_id for name in ids):
            return False
    return True


def _match_sequence(node: Node, sequence, index: int) -> bool:
    combinator, compound = sequence[index]
    if not _matches(node, compound):
        return False
    if index == 0:
        return True
    parent = node.parent
    if combinator == ">":
        return parent is not None and _match_sequence(parent, sequence, index - 1)
    while parent is not None and parent.tag not in (None, DOCUMENT_TAG):
        if _match_sequence(parent, sequence, index - 1):
            return True
        parent = parent.parent
    return False


def select_one(root: Node, selector: str) -> Node | None:
    groups = _parse_selector(selector)
    for node in _walk(root):
        for sequence in groups:
            if _match_sequence(node, sequence, len(sequence) - 1):
                return node
    return None
