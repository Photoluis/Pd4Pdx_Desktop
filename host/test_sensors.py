import json
import os
import struct
import tempfile
import unittest

import cpu_temp
import station_report as R
import sysmon
import win_gpu


class Store(dict):
    def value(self, k, d=None):
        return self.get(k, d)

    def setValue(self, k, v):
        self[k] = v

    def __bool__(self):
        return True


class Sensors(unittest.TestCase):
    def coretemp(self, temps, fahrenheit=0, delta=0):
        raw = bytearray(2688)
        struct.pack_into("<128I", raw, 1024, *[100] * 128)
        struct.pack_into("<2I", raw, 1536, len(temps), 1)
        struct.pack_into(f"<{len(temps)}f", raw, 1544, *temps)
        raw[2684], raw[2685] = fahrenheit, delta
        return bytes(raw)

    def test_core_temp(self):
        self.assertAlmostEqual(cpu_temp.parse_coretemp(self.coretemp([41, 55, 48])), 55)
        self.assertAlmostEqual(cpu_temp.parse_coretemp(self.coretemp([122, 131], fahrenheit=1)), 55)
        self.assertAlmostEqual(cpu_temp.parse_coretemp(self.coretemp([60, 45], delta=1)), 55)
        self.assertIsNone(cpu_temp.parse_coretemp(b"\0" * 2688))

    def test_lhm(self):
        def leaf(text, ident, v):
            return {"Text": text, "SensorId": ident, "Value": v, "Children": []}
        cpu = {"Text": "CPU", "ImageURL": "images_icon/cpu.png", "Children": [
            leaf("CPU Core #1", "/intelcpu/0/temperature/0", "71,0 °C"), leaf("CPU Package", "/intelcpu/0/temperature/9", "66,5 °C"),
            leaf("CPU Core #1 Distance to TjMax", "/intelcpu/0/temperature/5", "29,0 °C")]}
        gpu = {"Text": "GPU", "Children": [leaf("GPU Core", "/gpu-nvidia/0/temperature/0", "80,0 °C")]}
        self.assertEqual(cpu_temp.parse_lhm({"Children": [gpu, cpu]}), 66.5)
        self.assertIsNone(cpu_temp.parse_lhm({"Children": [gpu]}))

    def test_linux(self):
        with tempfile.TemporaryDirectory() as d:
            for n, name, t in ((0, "nvme", 90000), (1, "k10temp", 52500)):
                os.makedirs(os.path.join(d, f"hwmon{n}"))
                for f, v in (("name", name), ("temp1_input", t)):
                    with open(os.path.join(d, f"hwmon{n}", f), "w") as fh:
                        fh.write(str(v))
            self.assertEqual(cpu_temp.read_hwmon(d), 52.5)
            dev = os.path.join(d, "card0", "device")
            os.makedirs(os.path.join(dev, "hwmon", "hwmon3"))
            for f, v in (("gpu_busy_percent", 37), ("mem_info_vram_total", 8 * 2 ** 30), ("hwmon/hwmon3/temp1_input", 61000)):
                with open(os.path.join(dev, f), "w") as fh:
                    fh.write(str(v))
            g = sysmon.linux_gpus(d)
            self.assertEqual((g[0]["gpu"], g[0]["temp"], g[0]["mem_total"]), (37, 61, 8192))

    def test_gpu_engines(self):
        k = "pid_{}_luid_0x00000000_0x0000{}_phys_0_eng_{}_engtype_3D"
        r = win_gpu.by_adapter([(k.format(1, "ABCD", 0), 20), (k.format(2, "ABCD", 0), 15), (k.format(1, "ABCD", 4), 30),
                                (k.format(1, "0001", 0), 5), ("other", 99)])
        self.assertEqual(r, {(0, 0xABCD): 35, (0, 1): 5})


class Report(unittest.TestCase):
    DATA = {"call": "IQ7GC", "version": "1", "os": "x", "cpu": "c", "threads": 8, "ram_gb": 16, "gpu": "g"}

    def send(self, store, now=1000, data=None, answer=True):
        sent = []
        ok = R.send(store, data or self.DATA, "http://test.invalid", lambda u, d, t: sent.append(d) or {"ok": answer}, now)
        return ok, sent

    def test_nothing_without_consent(self):
        for s in (Store(), Store({R.KEY: "no"})):
            self.assertEqual(self.send(s), (False, []))

    def test_once_a_week_or_when_changed(self):
        s = Store({R.KEY: "yes"})
        ok, sent = self.send(s)
        self.assertTrue(ok)
        self.assertEqual((sent[0]["action"], len(sent[0]["token"])), ("station", 32))
        self.assertEqual(self.send(s, 2000)[1], [])
        self.assertTrue(self.send(s, 2000, {**self.DATA, "call": "DL1ABC"})[0])
        self.assertTrue(self.send(s, 2000 + R.EVERY_S, {**self.DATA, "call": "DL1ABC"})[0])

    def test_server_not_updated_is_tried_again(self):
        s = Store({R.KEY: "yes"})
        self.assertFalse(self.send(s, answer=False)[0])
        self.assertTrue(self.send(s)[0])

    def test_forget(self):
        s, asked = Store({R.KEY: "yes"}), []
        self.assertTrue(R.forget(s, "u", lambda *a: asked.append(a)) and not asked)      # never sent: nothing to delete
        self.send(s)
        self.assertTrue(R.forget(s, "u", lambda u, d, t: asked.append(d) or {"ok": True}))
        self.assertEqual(asked[0]["action"], "station_forget")
        self.assertEqual(s[R.LAST_KEY], "")

    def test_only_what_is_declared(self):
        d = R.collect("iq7gc", "0.67.0", ["A", "B"], {"rate": 4, "pct": 100, "cpu": 9})
        self.assertEqual(set(d), {"call", "version", "os", "cpu", "threads", "ram_gb", "gpu", "score", "class", "rate",
                                  "rate_pct", "cpu_load"})
        self.assertGreater(d["score"], 0)
        json.dumps(d)
        self.assertEqual([R.pc_class(1, 8, 16), R.pc_class(3, 4, 8), R.pc_class(9, 32, 64)], ["LOW", "MEDIUM", "HIGH"])


if __name__ == "__main__":
    unittest.main()
