# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1087 (audit 26 Dec): a printer's task id named files (<task>.mp4, <task>_aurora.mp4) unchecked — «../../x» from a
device on the LAN wrote outside the timelapse folder."""
from aurora import prt_lanmqtt


def test_c1087_a_task_id_that_is_a_path_never_reaches_the_history():
    fake = object.__new__(prt_lanmqtt.LanMqtt)
    fake._request = lambda code, body: {"history_task_list": [
        {"task_id": "../../etc/x", "task_name": "bad"}, {"task_id": "abc_123", "task_name": "good"}, {"task_id": ""}]}
    assert [t["task"] for t in fake.history()] == ["abc_123"]
