"""AMD and Intel GPU detection and power sampling in bmx.py, against fake sysfs trees laid out like the kernel's.

Run: python3 -m unittest discover -s tests -v   (standard library only; no GPU or vendor tool needed)
"""
import asyncio
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import bmx  # noqa: E402

GIB = 2 ** 30


class FakeMachine:
    """A temp dir holding sys/class/drm/cardN -> device symlinks, PCI device dirs, driver links, hwmon files, and a
    bin/ of shim vendor tools. PATH is replaced with that bin/ so the real nvidia-smi is never found."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp())
        self.drm = self.root / "class" / "drm"
        self.bin = self.root / "bin"
        for d in (self.drm, self.bin, self.root / "devices", self.root / "drivers"):
            d.mkdir(parents=True, exist_ok=True)

    def card(self, n, pci, vendor, device="0x0000", cls="0x030000", driver="amdgpu", vram=None, hwmon=None, busy=None,
             product=None):
        dev = self.root / "devices" / pci
        dev.mkdir(parents=True)
        for name, val in (("vendor", vendor), ("device", device), ("class", cls)):
            (dev / name).write_text(val + "\n")
        if vram is not None:
            (dev / "mem_info_vram_total").write_text("%d\n" % vram)
        if busy is not None:
            (dev / "gpu_busy_percent").write_text("%d\n" % busy)
        if product:
            (dev / "product_name").write_text(product + "\n")
        drv = self.root / "drivers" / driver
        drv.mkdir(exist_ok=True)
        (dev / "driver").symlink_to(drv)
        if hwmon is not None:
            h = dev / "hwmon" / ("hwmon%d" % n)
            h.mkdir(parents=True)
            for k, v in hwmon.items():
                (h / k).write_text("%d\n" % v)
        c = self.drm / ("card%d" % n)
        c.mkdir()
        (c / "device").symlink_to(dev)
        (self.drm / ("card%d-DP-1" % n)).mkdir()  # connectors sit beside cards and must be ignored
        return dev

    def tool(self, name, stdout):
        f = self.bin / name
        f.write_text("#!/bin/sh\n/bin/cat <<'EOF'\n%s\nEOF\n" % stdout)
        f.chmod(f.stat().st_mode | stat.S_IEXEC)

    def __enter__(self):
        self.path, self.drm_was = os.environ.get("PATH", ""), bmx.SYSFS_DRM
        os.environ["PATH"] = str(self.bin)  # only the shims: /bin is /usr/bin on most distros, and holds nvidia-smi
        bmx.SYSFS_DRM = str(self.drm)
        return self

    def __exit__(self, *a):
        os.environ["PATH"], bmx.SYSFS_DRM = self.path, self.drm_was


class Detect(unittest.TestCase):
    def test_amd_card_beside_cpu_graphics_and_bmc(self):
        with FakeMachine() as m:
            m.card(0, "0000:01:00.0", "0x1a03", driver="ast")  # server management chip
            m.card(1, "0000:03:00.0", "0x1002", device="0x7551", vram=32 * GIB, busy=97,
                   hwmon={"power1_average": 245_000_000, "power1_cap": 300_000_000})
            m.card(2, "0000:7c:00.0", "0x1002", device="0x13c0", vram=512 * 2 ** 20, hwmon={"power1_input": 5_000_000})
            m.tool("lspci", '0000:03:00.0 "VGA compatible controller" "Advanced Micro Devices, Inc. [AMD/ATI]" '
                            '"Navi 48 [Radeon AI PRO R9700]" -r00 "Advanced Micro Devices, Inc. [AMD/ATI]" "Device 0000"')
            g = bmx.sysfs_gpus()
            self.assertEqual(len(g), 1, g)
            self.assertEqual((g[0]["name"], g[0]["vram_gb"], g[0]["power_limit_w"]), ("AMD Radeon AI PRO R9700", 32, 300))
            self.assertAlmostEqual(bmx.sysfs_power(g[0], {}), 245.0)
            s = bmx.detect_system()
            self.assertEqual(s["gpus"], [{"name": "AMD Radeon AI PRO R9700", "vram_gb": 32, "power_limit_w": 300}])
            self.assertEqual(s["power_source"], "amdgpu hwmon")
            self.assertTrue(s["driver"].startswith("amdgpu (kernel "))

    def test_two_amd_cards_in_order(self):
        with FakeMachine() as m:
            m.card(1, "0000:03:00.0", "0x1002", vram=32 * GIB, hwmon={"power1_average": 1})
            m.card(0, "0000:02:00.0", "0x1002", vram=32 * GIB, hwmon={"power1_average": 1})
            self.assertEqual([x["pci"] for x in bmx.sysfs_gpus()], ["0000:02:00.0", "0000:03:00.0"])

    def test_strix_halo_alone_without_tools(self):
        with FakeMachine() as m:
            m.card(0, "0000:c5:00.0", "0x1002", device="0x1586", vram=512 * 2 ** 20, hwmon={"power1_input": 85_000_000})
            g = bmx.sysfs_gpus()
            self.assertEqual(len(g), 1)  # its small carve-out must not get it dropped as "integrated"
            self.assertEqual(g[0]["name"], "AMD GPU 0x1586")
            self.assertAlmostEqual(bmx.sysfs_power(g[0], {}), 85.0)

    def test_amd_smi_names_live_in_sibling_sections(self):
        with FakeMachine() as m:
            m.card(1, "0000:03:00.0", "0x1002", vram=32 * GIB, hwmon={"power1_average": 1})
            m.tool("amd-smi", json.dumps([{"gpu": 0, "asic": {"market_name": "AMD Radeon AI PRO R9700", "vendor_id": "0x1002"},
                                           "bus": {"bdf": "0000:03:00.0", "max_pcie_width": 16}}]))
            self.assertEqual(bmx.sysfs_gpus()[0]["name"], "AMD Radeon AI PRO R9700")

    def test_rocm_smi_names(self):
        with FakeMachine() as m:
            m.card(1, "0000:03:00.0", "0x1002", vram=24 * GIB, hwmon={"power1_average": 1})
            m.tool("rocm-smi", json.dumps({"card0": {"Card series": "Radeon RX 7900 XTX", "PCI Bus": "0000:03:00.0"}}))
            self.assertEqual(bmx.sysfs_gpus()[0]["name"], "Radeon RX 7900 XTX")

    def test_intel_arc_beside_integrated_graphics(self):
        with FakeMachine() as m:
            m.card(0, "0000:00:02.0", "0x8086", driver="i915")  # integrated: no hwmon
            arc = m.card(1, "0000:03:00.0", "0x8086", device="0xe20b", driver="xe",
                         hwmon={"energy1_input": 1_000_000_000, "power1_max": 190_000_000})
            m.tool("xpu-smi", json.dumps({"device_list": [{"device_id": 0, "device_name": "Intel(R) Arc(TM) B580 Graphics",
                                                           "pci_bdf_address": "0000:03:00.0",
                                                           "memory_physical_size_byte": str(12 * GIB)}]}))
            g = bmx.sysfs_gpus()
            self.assertEqual(len(g), 1, g)
            self.assertEqual((g[0]["name"], g[0]["vram_gb"], g[0]["power_limit_w"]), ("Intel(R) Arc(TM) B580 Graphics", 12, 190))
            last = {}
            self.assertIsNone(bmx.sysfs_power(g[0], last))  # the first energy reading only primes the counter
            time.sleep(0.2)
            (arc / "hwmon" / "hwmon1" / "energy1_input").write_text("%d\n" % (1_000_000_000 + 30_000_000))  # +30 J
            w = bmx.sysfs_power(g[0], last)
            self.assertTrue(100 < w < 160, w)  # 30 J over ~0.2 s
            self.assertEqual(bmx.detect_system()["power_source"], "Intel hwmon")

    def test_no_amd_or_intel_gpu(self):
        with FakeMachine() as m:
            m.card(0, "0000:01:00.0", "0x1a03", driver="ast")
            self.assertEqual(bmx.sysfs_gpus(), [])
            self.assertNotIn("gpus", bmx.detect_system())


class Sample(unittest.TestCase):
    def test_sampler_writes_rows_from_sysfs(self):
        with FakeMachine() as m:
            m.card(1, "0000:03:00.0", "0x1002", vram=32 * GIB, busy=88, hwmon={"power1_average": 210_000_000})
            m.card(2, "0000:04:00.0", "0x1002", vram=32 * GIB, busy=91, hwmon={"power1_average": 230_000_000})

            async def go():
                stop, out = asyncio.Event(), []
                task = asyncio.create_task(bmx.sample_gpus(stop, time.perf_counter(), out))
                await asyncio.sleep(0.8)
                stop.set()
                await task
                return out
            out = asyncio.run(go())
            self.assertGreaterEqual(len(out), 2)
            self.assertEqual(out[0][1], [210.0, 230.0])
            self.assertEqual(out[0][2], [88.0, 91.0])


if __name__ == "__main__":
    unittest.main()
