# SPDX-License-Identifier: Apache-2.0
"""C1015: the bench's KWin draws on a render node that is not an NVIDIA's, shown that node alone (Mesa 26.2's
software path asks the kernel for dumb buffers on a render node and gets EACCES)."""
from pathlib import Path


def _drm(tmp: Path, nodes: dict) -> tuple:
    dri, sysdrm = tmp / "dri", tmp / "drm"
    dri.mkdir()
    for name, driver in nodes.items():
        (dri / name).touch()
        d = sysdrm / name / "device"
        d.mkdir(parents=True)
        (tmp / "drivers" / driver).mkdir(parents=True, exist_ok=True)
        (d / "driver").symlink_to(tmp / "drivers" / driver)
    return dri, sysdrm


def test_the_first_node_not_an_nvidia_is_chosen(tmp_path, monkeypatch):
    from desk.bench import bench, guard
    dri, sysdrm = _drm(tmp_path, {"renderD128": "nvidia", "renderD129": "amdgpu", "renderD130": "nvidia"})
    real = guard.shared_render_node
    monkeypatch.setattr(guard, "shared_render_node", lambda p: real(p.replace(str(dri), "/dev/dri"), drm=sysdrm))
    assert bench.drawing_node(dri) == str(dri / "renderD129")


def test_only_nvidia_nodes_means_software(tmp_path, monkeypatch):
    from desk.bench import bench, guard
    dri, sysdrm = _drm(tmp_path, {"renderD128": "nvidia"})
    real = guard.shared_render_node
    monkeypatch.setattr(guard, "shared_render_node", lambda p: real(p.replace(str(dri), "/dev/dri"), drm=sysdrm))
    assert bench.drawing_node(dri) == ""


def test_kwin_sees_its_node_alone(monkeypatch):
    from desk.bench import bench
    monkeypatch.setattr(bench.os, "access", lambda p, m: True)
    argv = bench.kwin_argv("/dev/dri/renderD129", ["/usr/bin/kwin_wayland", "--virtual"])
    assert argv[0] == bench.BWRAP and argv[-2:] == ["/usr/bin/kwin_wayland", "--virtual"]
    i = argv.index("--tmpfs")
    assert argv[i + 1] == "/dev/dri" and argv[i + 2:i + 5] == ["--dev-bind", "/dev/dri/renderD129", "/dev/dri/renderD129"]
    assert bench.kwin_argv("", ["/usr/bin/kwin_wayland"]) == ["/usr/bin/kwin_wayland"]
    assert "LIBGL_ALWAYS_SOFTWARE" not in bench.HARDWARE_GL and "MESA_LOADER_DRIVER_OVERRIDE" not in bench.HARDWARE_GL
