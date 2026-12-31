"""v0.58.0: AMSAT status page reader (a small page written here, no network)."""
import os
import tempfile
import unittest

import amsat_status as A

PAGE = """<script>
tips.a1 = new Array( 5, 5, 120, 'Heard<br>N1CALL<br>JN61fv<br>2026-12-30 10:00 UTC<br><br><font color=#999999><s>Heard<br>X<br>AA00<br>2026-12-30 09:00 UTC</s></font>');
tips.a2 = new Array( 5, 5, 120, 'Not Heard<br>N2CALL<br>IO91<br>2026-12-29 22:00 UTC');
tips.a3 = new Array( 5, 5, 120, 'Telemetry Only<br>N3CALL<br>FN20<br>2026-12-30 08:00 UTC');
</script>
<tr> <td align="right"><a target="_new" href="x">SO-50_[FM]</a></td>
<td width=9 bgcolor="C0C0C0"> </td><td width=9 bgcolor="#648fff"><a href=javascript:void(0) onMouseOver=docTips.show('a1') onMouseOut=docTips.hide()>1</a></td>
<td width=9 bgcolor="#dc267f"><a href=javascript:void(0) onMouseOver=docTips.show('a2') onMouseOut=docTips.hide()>1</a></td></tr>
<tr> <td align="right"><a target="_new" href="x">RS40S_[SSTV]</a></td>
<td width=9 bgcolor="#ffb000"><a href=javascript:void(0) onMouseOver=docTips.show('a3') onMouseOut=docTips.hide()>1</a></td></tr>
<tr> <td align="right"><a target="_new" href="x">AO-7_[U/v]</a></td><td width=9 bgcolor="C0C0C0"> </td></tr>
"""


class Tests(unittest.TestCase):
    def test_parse(self):
        d = A.parse(PAGE)
        self.assertEqual(sorted(d), ["AO-7", "SO-50", "UMKA-1"])
        m = d["SO-50"]["modes"][0]
        self.assertEqual((m["mode"], m["status"], len(m["cells"])), ("FM", "active", 3))
        self.assertEqual([r["call"] for r in m["reports"]], ["N1CALL", "N2CALL"])   # struck-out one dropped
        self.assertEqual(A.overall(d["UMKA-1"]), "beacon")
        self.assertEqual(d["UMKA-1"]["amsat"], "RS40S")
        self.assertEqual(A.overall(d["AO-7"]), "none")
        self.assertEqual(A.last_report(d["SO-50"])["time"], "2026-12-30 10:00")

    def test_names(self):
        self.assertEqual(A.split_name("AO-129_[U/u_Digi]"), ("AO-129", "U/u Digi"))
        self.assertEqual(A.our_name("RS38S"), "VIZARD-METEO")

    def test_cache(self):
        p = os.path.join(tempfile.mkdtemp(), "a.json")
        d, when = A.update(get=lambda: PAGE, path=p)
        self.assertEqual(A.load_cache(p)[0].keys(), d.keys())
        with self.assertRaises(ValueError):
            A.update(get=lambda: "<html></html>", path=p)
        self.assertEqual(A.load_cache(p)[0].keys(), d.keys())     # failed update keeps the cache


if __name__ == "__main__":
    unittest.main()
