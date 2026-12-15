"""Strict YAML for the prohibition lists.

Plain YAML loading can change what a list says without an error:

- a key repeated in one mapping keeps only the last copy;
- a merge key (``<<``) folds another mapping in, and an explicit key then
  silently overrides the merged one, so a whole ``entries:`` section or an
  entry's ``pattern:`` can be dropped;
- an anchor (``&a``) and alias (``*a``) make one written value stand for
  another, which is how a merge key is usually fed.

:func:`load_strict` refuses all of these, naming what it found and where
(line and column), never the key, anchor or alias text: in the private file
that text can be a private literal. A list file has no use for any of them.
"""


from __future__ import annotations

from typing import Any

import yaml

MERGE_TAG = "tag:yaml.org,2002:merge"


class StrictYamlError(yaml.YAMLError):
    """The text is YAML, but uses a construct a list file may not use."""


def _line(mark) -> int:
    return mark.line + 1


def _where(mark) -> str:
    return f"line {mark.line + 1} column {mark.column + 1}"


def refuse_anchors_and_aliases(raw: str) -> None:
    """Walk the event stream: any anchor or alias refuses."""
    for event in yaml.parse(raw, Loader=yaml.SafeLoader):
        if isinstance(event, yaml.AliasEvent):
            raise StrictYamlError(f"alias at {_where(event.start_mark)}")
        if getattr(event, "anchor", None) is not None:
            raise StrictYamlError(f"anchor at {_where(event.start_mark)}")


class StrictLoader(yaml.SafeLoader):
    """SafeLoader that refuses a merge key and a key repeated in any one
    mapping, at any depth."""

    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            seen: dict[Any, int] = {}
            for key_node, _value in node.value:
                line = _line(key_node.start_mark)
                if key_node.tag == MERGE_TAG:
                    raise StrictYamlError(f"merge key '<<' at line {line}")
                key = self.construct_object(key_node, deep=True)
                try:
                    hash(key)
                except TypeError:
                    continue  # the base constructor refuses an unhashable key itself
                if key in seen:
                    raise StrictYamlError(
                        f"duplicate key at {_where(key_node.start_mark)} (first at line {seen[key]})")
                seen[key] = line
        return super().construct_mapping(node, deep=deep)

    def flatten_mapping(self, node):
        # SafeLoader resolves '<<' here, BEFORE construct_mapping sees the
        # keys; refuse first so a merge can never be applied.
        for key_node, _value in node.value:
            if key_node.tag == MERGE_TAG:
                raise StrictYamlError(f"merge key '<<' at line {_line(key_node.start_mark)}")
        return super().flatten_mapping(node)


def load_strict(raw: str) -> Any:
    """``yaml.safe_load`` that raises :class:`StrictYamlError` on an anchor,
    an alias, a merge key or a duplicate key; other YAML errors propagate as
    ``yaml.YAMLError``."""
    refuse_anchors_and_aliases(raw)
    return yaml.load(raw, Loader=StrictLoader)  # noqa: S506 -- a SafeLoader subclass


__all__ = ["MERGE_TAG", "StrictLoader", "StrictYamlError", "load_strict", "refuse_anchors_and_aliases"]
