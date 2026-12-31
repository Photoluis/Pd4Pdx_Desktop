"""v0.68.0: small QR code generator (byte mode, level L, versions 3 and 5: up to 106 bytes), no dependencies.

Enough for the address of an ntfy channel. matrix(text) -> list of rows of booleans (True = dark), no quiet zone.
"""
_SPEC = {3: (55, 15, 22), 5: (108, 26, 30)}         # version: (data codewords, error correction codewords, alignment)

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 256:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _ecc(data, n):
    gen = [1]
    for i in range(n):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            if g:
                nxt[j + 1] ^= _EXP[_LOG[g] + i]
        gen = nxt
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, n + 1):
                if gen[j]:
                    rem[i + j] ^= _EXP[_LOG[gen[j]] + _LOG[c]]
    return rem[-n:]


def _codewords(raw, version):
    nd, ne, _ = _SPEC[version]
    bits = "0100" + format(len(raw), "08b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, nd * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    i = 0
    while len(data) < nd:
        data.append(pad[i % 2])
        i += 1
    return data + _ecc(data, ne)


_MASKS = (lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
          lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
          lambda r, c: r * c % 2 + r * c % 3 == 0, lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
          lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0)


def _penalty(m):
    n, score = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            run = 1
            for a, b in zip(line, line[1:]):
                run = run + 1 if a == b else 1
                score += 3 if run == 5 else 1 if run > 5 else 0
    for r in range(n - 1):
        for c in range(n - 1):
            score += 3 * (m[r][c] == m[r + 1][c] == m[r][c + 1] == m[r + 1][c + 1])
    return score


def matrix(text):
    raw = text.encode("utf-8")
    version = 3 if len(raw) <= 53 else 5
    if len(raw) > 106:
        raise ValueError("text too long for this QR code")
    size, align = 17 + 4 * version, _SPEC[version][2]
    base = [[None] * size for _ in range(size)]
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < size and 0 <= c0 + c < size:
                    d = max(abs(r - 3), abs(c - 3))
                    base[r0 + r][c0 + c] = d in (0, 1, 3)
    for i in range(8, size - 8):
        base[6][i] = base[i][6] = i % 2 == 0
    for r in range(-2, 3):
        for c in range(-2, 3):
            base[align + r][align + c] = max(abs(r), abs(c)) != 1
    fmt = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]
    fmt2 = [(size - 1 - i, 8) for i in range(7)] + [(8, size - 8 + i) for i in range(8)]
    for r, c in fmt + fmt2 + [(size - 8, 8)]:
        base[r][c] = True
    bits = "".join(format(b, "08b") for b in _codewords(raw, version))
    cells, up, c = [], True, size - 1
    while c > 0:
        if c == 6:
            c -= 1
        for r in (range(size - 1, -1, -1) if up else range(size)):
            for cc in (c, c - 1):
                if base[r][cc] is None:
                    cells.append((r, cc))
        up = not up
        c -= 2
    best = None
    for k, fn in enumerate(_MASKS):
        m = [row[:] for row in base]
        for i, (r, c) in enumerate(cells):
            m[r][c] = (i < len(bits) and bits[i] == "1") != fn(r, c)
        f = (1 << 3) | k                                    # level L = 01
        rem = f << 10
        for i in range(14, 9, -1):
            if rem >> i & 1:
                rem ^= 0x537 << (i - 10)
        word = (f << 10 | rem) ^ 0x5412
        for i in range(15):
            bit = bool(word >> (14 - i) & 1)
            m[fmt[i][0]][fmt[i][1]] = bit
            m[fmt2[i][0]][fmt2[i][1]] = bit
        s = _penalty(m)
        if best is None or s < best[0]:
            best = (s, m)
    return best[1]
