"""Checkers engine (English draughts, OpenSpiel dialect) for make.fun tiny-checkers.

Readable source; main.py is this file compressed. The engine talks to the env
at MAKEFUN_ENV_URL only, searches on a fixed node budget (never a clock) so a
replay is identical, and prints one machine-readable line per game on stderr.
"""

import http.client, json, os, sys
from urllib.parse import urlparse

R = range
MAN, KING = 1, 2
VAL = (0, 100, 165, 100, 165)
MATE = 9000


def sq(r, c):
    return 4 * r + c // 2 if 0 <= r < 8 and 0 <= c < 8 else -1


T = []
for s in R(32):
    r, c = s // 4, 2 * (s % 4) + s // 4 % 2
    T.append([(sq(r + a, c + b), sq(r + 2 * a, c + 2 * b))
              for a, b in ((1, 1), (1, -1), (-1, 1), (-1, -1))])

CEN = [min(s // 4, 7 - s // 4) + min(2 * (s % 4) + s // 4 % 2, 7 - 2 * (s % 4) - s // 4 % 2)
       for s in R(32)]
PST = [0] * 64
for s in R(32):
    PST[s] = 4 * (s // 4) + 3 * CEN[s] - 6 * (s // 4 == 0)
    PST[32 + s] = 4 * (7 - s // 4) + 3 * CEN[s] - 6 * (s // 4 == 7)
KPST = [18 * CEN[s] for s in R(32)]
KPST[3] = KPST[28] = KPST[7] = KPST[24] = 46


def jm(b, s, p, k, ds, path, caps, out):
    live = 0
    T_, path_, caps_ = T, path, caps
    for d in ds:
        v, land = T_[s][d]
        if land >= 0 and b[land] == 0 and b[v] * p < 0:
            live = 1
            x = b[v]
            b[v] = 0
            path_.append(land)
            caps_.append(v)
            if not k and (land >= 28 if p > 0 else land < 4):
                out.append((tuple(path_), tuple(caps_)))
            else:
                jm(b, land, p, k, ds, path_, caps_, out)
            path_.pop()
            caps_.pop()
            b[v] = x
    if not live and caps:
        out.append((tuple(path), tuple(caps)))


def gen(b, p):
    caps, steps = [], []
    for s in R(32):
        v = b[s]
        if v * p <= 0:
            continue
        k = v * v == 4
        ds = (0, 1, 2, 3) if k else ((0, 1) if p > 0 else (2, 3))
        b[s] = 0
        jm(b, s, p, k, ds, [s], [], caps)
        b[s] = v
        if not caps:
            for d in ds:
                o = T[s][d][0]
                if o >= 0 and b[o] == 0:
                    steps.append(((s, o), ()))
    return caps or steps


def mk(b, m):
    b = b[:]
    path, caps = m
    v = b[path[0]]
    b[path[0]] = 0
    for c in caps:
        b[c] = 0
    e = path[-1]
    if v == 1 and e >= 28:
        v = 2
    elif v == -1 and e < 4:
        v = -2
    b[e] = v
    return b


def kingdist(s):
    r, c = s // 4, 2 * (s % 4) + s // 4 % 2
    return min(r + c, 14 - r - c)


MB = [100 + x for x in PST[:32]]
MW = [100 + x for x in PST[32:]]
KB = [165 + x for x in KPST]
KD = [kingdist(s) for s in R(32)]
STEPM = [[T[s][d][0] for d in (0, 1)] for s in R(32)]
STEPW = [[T[s][d][0] for d in (2, 3)] for s in R(32)]
STEPS = [[T[s][0][0], T[s][1][0], T[s][2][0], T[s][3][0]] for s in R(32)]


def ev(b, p):
    """Material, piece squares, mobility, trade and king mop-up, for the mover."""
    t = 0
    n = 0
    kd = 0
    kb = kw = 0
    for s in R(32):
        v = b[s]
        if v:
            n += 1
            if v == 1:
                t += MB[s]
                for o in STEPM[s]:
                    if o >= 0 and b[o] == 0:
                        t += 3
            elif v == 2:
                t += KB[s]
                kb = 1
                for o in STEPS[s]:
                    if o >= 0 and b[o] == 0:
                        t += 3
            elif v == -1:
                t -= MW[s]
                for o in STEPW[s]:
                    if o >= 0 and b[o] == 0:
                        t -= 3
            else:
                t -= KB[s]
                kw = 1
                for o in STEPS[s]:
                    if o >= 0 and b[o] == 0:
                        t -= 3
    t += t * (24 - n) // 112
    if 0 and n <= 10 and kb and kw:
        for s in R(32):
            v = b[s]
            if v == 2:
                kd -= KD[s]
            elif v == -2:
                kd += KD[s]
        t += kd * 6
    return t * p


class Out(Exception):
    pass


TT = {}
KIL = {}
HIST = {}
N = L = 0


def sr(b, p, d, a, be, nc, pl):
    global N
    N += 1
    if N > L:
        raise Out
    if nc >= 40:
        return 0
    ms = gen(b, p)
    if not ms:
        return -MATE + pl
    q = not ms[0][1]
    if d <= 0 and q:
        return ev(b, p)
    tm = None
    if d > 0:
        key = (tuple(b), p)
        h = TT.get(key)
        if h:
            tm = h[3]
            if h[0] >= d:
                if h[1] == 0:
                    return h[2]
                if h[1] == 1 and h[2] >= be:
                    return h[2]
                if h[1] == 2 and h[2] <= a:
                    return h[2]
        if not tm and q and abs(a) < MATE - 200 and ev(b, p) - 70 * d >= be:
            return ev(b, p) - 90 * d
    a0 = a
    kl = KIL.get(pl, ())
    def order(m):
        c = m[1]
        q = 0
        for x in c:
            q += 160 if b[x] * b[x] == 4 else 100
        q -= 12 if b[m[0][0]] * b[m[0][0]] == 4 else 8
        return (m[0] != tm, q + 40 * (m[0] in kl) + HIST.get((tuple(m[0]), pl), 0) // 8,
                30 * (b[m[0][0]] == 1 and m[0][-1] >= 28) + len(m[1]))
    ms.sort(key=order, reverse=True)
    bs = -MATE * 2
    bm = ms[0]
    for i, m in enumerate(ms):
        r = 1 if (i > 2 and d > 2 and not m[1] and abs(a) < MATE - 200) else 0
        nb = 0 if m[1] else nc + 1
        nw = -a - 1 if (i and abs(a) < MATE - 200) else -be
        sc = -sr(mk(b, m), -p, d - 1 - r, nw, -a, nb, pl + 1)
        if sc > a and nw != -be:
            sc = -sr(mk(b, m), -p, d - 1 - r, -be, -a, nb, pl + 1)
        if sc > a and r:
            sc = -sr(mk(b, m), -p, d - 1, -be, -a, nb, pl + 1)
        if sc > bs:
            bs = sc
            bm = m
            if sc > a:
                a = sc
                if a >= be:
                    if not m[1]:
                        KIL[pl] = (m[0], kl[0] if kl else None)
                        k0 = tuple(m[0])
                        HIST[(k0, pl)] = HIST.get((k0, pl), 0) + d * d
                    break
    if d > 0:
        TT[key] = (d, 0 if a0 < bs < be else (1 if bs >= be else 2), bs, bm[0])
    return bs


def best(b, p, nc, lim):
    global N, L
    if len(TT) > 300000:
        TT.clear()
    HIST.clear()
    ms = gen(b, p)
    if len(ms) == 1:
        return ms[0], 0
    bm = ms[0]
    N = 0
    L = lim
    sc0 = 0
    for d in R(1, 40):
        w = MATE * 2
        a, be = sc0 - w, sc0 + w
        cur = None
        ms.sort(key=lambda m: (m is not bm), reverse=True)
        try:
            while True:
                a2 = -MATE * 2 if a < -MATE else a
                for m in ms:
                    sc = -sr(mk(b, m), -p, d - 1, -be, -a2, 0 if m[1] else nc + 1, 1)
                    if sc > a2:
                        a2 = sc
                        cur = m
                        if a2 >= be:
                            break
                if a2 >= be and be < MATE:
                    be = MATE * 2
                elif a2 <= a and a > -MATE:
                    a = -MATE * 2
                else:
                    break
            if cur is None:
                break
            bm = cur
            sc0 = a2
            if abs(sc0) > MATE - 200:
                break
        except Out:
            break
    return bm, N


M = {".": 0, "b": 1, "B": 2, "w": -1, "W": -2}


def nm(s):
    return "abcdefgh"[2 * (s % 4) + s // 4 % 2] + str(s // 4 + 1)


def main():
    u = urlparse(os.environ["MAKEFUN_ENV_URL"])
    c = http.client.HTTPConnection(u.hostname, u.port)

    def post(q, o):
        c.request("POST", q, json.dumps(o), {"Content-Type": "application/json"})
        return json.loads(c.getresponse().read())

    global POOL
    gi = 0
    while True:
        g = post("/game", {})
        gi += 1
        my = 0
        if g["status"] == "done":
            print(json.dumps(g), file=sys.stderr, flush=True)
            break
        while g["status"] == "your_move":
            ps, sd, nc = g["position"].split()
            b = [M[x] for x in ps]
            p = 1 if sd == "b" else -1
            mv = g["legal_moves"][0]
            if len(g["legal_moves"]) > 1:
                my += 1
                bud = min(CAP, POOL // max(6, (24 - gi) * 26 - my))
                if g["clock_left_ms"] < 3000:
                    bud = min(bud, 5000)
                m, n = best(b, p, int(nc), bud)
                POOL -= n
                s = "".join(map(nm, m[0]))
                if s in g["legal_moves"]:
                    mv = s
            g = post("/move", {"game": g["game"], "move": mv})
        print("g%d l%d %s %s %s" % (g["game"], g["level"], g["opponent_rating"],
                                    g["colour"], g["outcome"]), file=sys.stderr, flush=True)


CAP = int(os.environ.get("BUDGET", "28000"))
POOL = int(os.environ.get("POOL", "17000000"))

if __name__ == "__main__":
    main()
