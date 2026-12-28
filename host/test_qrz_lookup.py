"""v0.51.0: QRZ.com XML client with fake answers (no network), sealed password."""
import io
import os
import tempfile
import unittest
import urllib.parse

import qrz_lookup

NS = 'xmlns="http://xmldata.qrz.com"'
LOGIN = f'<?xml version="1.0"?><QRZDatabase {NS}><Session><Key>abc123</Key><Count>1</Count></Session></QRZDatabase>'
FOUND = (f'<?xml version="1.0"?><QRZDatabase {NS}><Callsign><call>N1CALL</call><fname>Mario</fname>'
         f'<name>Rossi</name><addr2>Bari</addr2><country>Italy</country><grid>JN81FC</grid><lat>41.1</lat>'
         f'<lon>16.8</lon></Callsign><Session><Key>abc123</Key></Session></QRZDatabase>')
NOTFOUND = f'<QRZDatabase {NS}><Session><Error>Not found: N9XXX</Error><Key>abc123</Key></Session></QRZDatabase>'
EXPIRED = f'<QRZDatabase {NS}><Session><Error>Session Timeout</Error></Session></QRZDatabase>'
BADPW = f'<QRZDatabase {NS}><Session><Error>Username/password incorrect</Error></Session></QRZDatabase>'


class R(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake(answers, seen):
    def opener(req, timeout):
        q = dict(urllib.parse.parse_qsl(req.full_url.split("?", 1)[1]))
        seen.append(q)
        return R(answers(q).encode())
    return opener


class QrzTests(unittest.TestCase):
    def test_lookup_and_cache(self):
        seen = []
        c = qrz_lookup.Client("me", "pw", fake(lambda q: LOGIN if "password" in q else FOUND, seen))
        info = c.lookup("n1call")
        self.assertEqual((info["name"], info["grid"], info["country"]), ("Mario Rossi", "JN81FC", "Italy"))
        c.lookup("N1CALL")
        self.assertEqual(len(seen), 2)                              # login + one lookup, then the cache

    def test_not_found_and_bad_password(self):
        c = qrz_lookup.Client("me", "pw", fake(lambda q: LOGIN if "password" in q else NOTFOUND, []))
        with self.assertRaises(qrz_lookup.QrzError) as e:
            c.lookup("N9XXX")
        self.assertIn("Not found", str(e.exception))
        c = qrz_lookup.Client("me", "bad", fake(lambda q: BADPW, []))
        with self.assertRaises(qrz_lookup.QrzError) as e:
            c.lookup("N1CALL")
        self.assertIn("incorrect", str(e.exception))
        with self.assertRaises(qrz_lookup.QrzError):
            qrz_lookup.Client("", "").lookup("N1CALL")

    def test_session_expired_relogin(self):
        seen, state = [], {"n": 0}

        def ans(q):
            if "password" in q:
                return LOGIN
            state["n"] += 1
            return EXPIRED if state["n"] == 1 else FOUND
        c = qrz_lookup.Client("me", "pw", fake(ans, seen))
        c.key = "old"
        self.assertEqual(c.lookup("N1CALL")["call"], "N1CALL")
        self.assertEqual(sum("password" in q for q in seen), 1)

    def test_account_sealed(self):
        path = os.path.join(tempfile.mkdtemp(), "qrz.json")
        qrz_lookup.save_account("me", "s3cret pw", path)
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("s3cret", f.read())
        self.assertEqual(qrz_lookup.load_account(path), ("me", "s3cret pw"))


if __name__ == "__main__":
    unittest.main()
