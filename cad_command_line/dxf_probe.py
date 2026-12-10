"""Check placed ACIS references and the presence of their modeling streams."""

from typing import NamedTuple
from .dxf_payload import ACIS_TYPES, read_model


class AcisProbe(NamedTuple):
    handles: frozenset
    missing: frozenset


def placed_handles(model):
    """Yield definition handles reachable from the selected drawing spaces."""
    pending = [model.entities]
    visited = set()
    while pending:
        for entity in pending.pop():
            if entity.kind in ACIS_TYPES:
                yield entity.handle
            else:
                block_name = entity.get(2, "").upper()
                if block_name in model.blocks and block_name not in visited:
                    visited.add(block_name)
                    pending.append(model.blocks[block_name].entities)


def contains_acis(path, *, paper_space=False):
    model = read_model(path, load_payloads=False, paper_space=paper_space)
    return next(placed_handles(model), None) is not None


def probe_acis(path, *, paper_space=False):
    available = set()
    model = read_model(path, load_payloads=False, paper_space=paper_space, payload_handles=available)
    handles = frozenset(placed_handles(model))
    return AcisProbe(handles, handles.difference(available))
