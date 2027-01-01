"""Phase I (I-1, LD-I-4) — safety-order tag cross-process contract.

The string "safety" is the contract that ties together the producers (NS
hard_floor_stop + every strategy close, NT-V3 SDK closes) and the future
consumer (NT-core never-drop lane / I-1a backstop). A rename in one repo would
silently disable the never-drop lane with no other failure. This gate pins each
copy to the literal "safety" via AST extraction (no heavy NT imports), so all
copies stay transitively equal.
"""
from __future__ import annotations

import ast
import os

_HERE = os.path.dirname(__file__)
_REPO = os.path.abspath(os.path.join(_HERE, ".."))
CONTRACT_VALUE = "safety"


def _extract_const(path: str, name: str):
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if (
                    isinstance(tgt, ast.Name)
                    and tgt.id == name
                    and isinstance(node.value, ast.Constant)
                ):
                    return node.value.value
    return None


def test_ntv3_sdk_safety_tag_matches_contract():
    val = _extract_const(os.path.join(_REPO, "nui", "sdk", "client.py"), "SAFETY_ORDER_TAG")
    assert val == CONTRACT_VALUE, f"NT-V3 SAFETY_ORDER_TAG={val!r} != {CONTRACT_VALUE!r}"


def test_ns_hard_floor_safety_tag_matches_contract_if_present():
    strategies = os.environ.get(
        "NT_V3_NS_STRATEGIES_DIR",
        os.path.join(_REPO, "..", "Nautilus_Strategies", "strategies"),
    )
    assert strategies and os.path.isabs(strategies)
    path = os.path.join(strategies, "shared", "hard_floor_stop.py")
    val = _extract_const(path, "SAFETY_ORDER_TAG")
    assert val == CONTRACT_VALUE, f"NS SAFETY_ORDER_TAG={val!r} != {CONTRACT_VALUE!r}"
