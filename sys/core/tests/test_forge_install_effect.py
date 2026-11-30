# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C794: a forged plugin's install approval is labelled from its manifest, not «external» for every plugin."""
from aurora.agt_forge_label import install_effect


def test_c794_a_read_only_plugin_without_network_is_labelled_read():
    assert install_effect({"effects": {"list": "read", "find": "read"}, "sandbox": {"network": False}}) == "read"


def test_c794_the_strongest_tool_and_the_cage_decide_the_label():
    assert install_effect({"effects": {"a": "read", "b": "write_local"}, "sandbox": {"network": False}}) == "write_local"
    assert install_effect({"effects": {"a": "read"}, "sandbox": {"network": False, "write": ["AURORA_PROJECTS_DIR"]}}) == "write_local"
    assert install_effect({"effects": {"a": "read"}, "sandbox": {"network": True}}) == "external"
    assert install_effect({"effects": {"a": "read"}}) == "external"                     # network not said: external
    assert install_effect({"effects": {"a": "send"}, "sandbox": {"network": False}}) == "external"   # unknown
    assert install_effect({}) == "external"
