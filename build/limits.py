# Posted speed limits as road files whose names are the numbers (docs/PLAN_NAV.md): limits/<cell>.json and limits.json (cell -> sum).
#   python -X utf8 -I tool/roads/limits.py <folder with OpenStreetMap rows [maxspeed, highway, ref, line] as JSON> <SK National Road Network .gpkg> <new folder>
# OpenStreetMap first; Saskatchewan's government numbers only where OpenStreetMap has none, on roads without a highway number and up to 80:
# compared with OpenStreetMap they are wrong on a third of the numbered highways (80 instead of 100 or 110), but the same on 93 % of the other roads.
# Lines are cut at the cell borders.
import collections, glob, hashlib, json, math, os, sqlite3, struct, sys

SRC, GPKG, OUT = sys.argv[1:4]
KINDS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'road'}
CELL = 50000
cells = collections.defaultdict(list)


def limit(text):
    """Whole km/h only: "55 mph", "signals" or "none" are no limit for this map."""
    return int(text) if text and text.isdigit() and int(text) % 10 == 0 and 20 <= int(text) <= 120 else None


def thin(p, tol=4.0):
    """Douglas-Peucker in metres; p = [(x, y)] in 1e-5 degrees."""
    if len(p) < 3: return p
    kx = math.cos(math.radians(p[0][1] / 1e5)) * 1.1132
    keep, todo = {0, len(p) - 1}, [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        ax, ay = p[a]; dx, dy = (p[b][0] - ax) * kx, (p[b][1] - ay) * 1.1132
        n = dx * dx + dy * dy; far, at = tol, 0
        for i in range(a + 1, b):
            x, y = (p[i][0] - ax) * kx, (p[i][1] - ay) * 1.1132
            t = max(0, min(1, (x * dx + y * dy) / n)) if n else 0
            d = math.hypot(x - t * dx, y - t * dy)
            if d > far: far, at = d, i
        if at: keep.add(at); todo += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


def put(pts, v):
    run, where = [], None
    for a, b in zip(pts, pts[1:]):
        if a == b: continue
        c = ((a[0] + b[0]) // 2 // CELL, (a[1] + b[1]) // 2 // CELL)
        if c != where:
            if len(run) > 1: cells[where].append((v, thin(run)))
            run, where = [a], c
        run.append(b)
    if len(run) > 1: cells[where].append((v, thin(run)))


seen, near, stats = set(), set(), collections.Counter()
G = 60  # about 60 m by 35-40 m


def spots(a, b):
    n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 40) + 1
    return ((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1))


for f in sorted(glob.glob(os.path.join(SRC, '*.json'))):
    for text, kind, ref, geo in json.load(open(f, encoding='utf-8')):
        v = limit(text)
        if v is None or kind.removesuffix('_link') not in KINDS: continue
        pts = [(round(x * 1e5), round(y * 1e5)) for x, y in geo]
        if len(pts) < 2: continue
        # The United States count in miles; Vancouver Island lies south of 49.
        if min(y for _, y in pts) < 4900000 and not (pts[0][0] < -12325000 and pts[0][1] > 4828000): continue
        key = (v, pts[0], pts[-1], len(pts))
        if key in seen: continue  # in two boxes
        seen.add(key); put(pts, v); stats['OpenStreetMap'] += 1
        for a, b in zip(pts, pts[1:]):
            for x, y in spots(a, b): near.add((int(x // G), int(y // G)))


def lines(blob):
    """GeoPackage (multi) line string -> lists of (x, y), EPSG:4617 = degrees."""
    env = [0, 32, 48, 48, 64][(blob[3] >> 1) & 7]
    def read(o):
        e = '<' if blob[o] else '>'
        t, n = struct.unpack_from(e + 'II', blob, o + 1); o += 9
        base, dim = t % 1000, 2 + (t // 1000 in (1, 2)) + 2 * (t // 1000 == 3)
        if base == 5:
            out = []
            for _ in range(n):
                got, o = read(o); out += got
            return out, o
        v = struct.unpack_from(f'{e}{n * dim}d', blob, o)
        return [[(round(v[i] * 1e5), round(v[i + 1] * 1e5)) for i in range(0, n * dim, dim)]], o + 8 * n * dim
    return read(8 + env)[0]


db = sqlite3.connect(f'file:{GPKG}?mode=ro', uri=True)
table = next(r[0] for r in db.execute('select table_name from gpkg_contents') if 'ROADSEG' in r[0])
col = {r[1].upper(): r[1] for r in db.execute(f'pragma table_info("{table}")')}
shape = db.execute('select column_name from gpkg_geometry_columns where table_name=?', (table,)).fetchone()[0]
same = collections.Counter()
for v, blob in db.execute(f'select "{col["SPEED"]}", "{shape}" from "{table}" where "{col["SPEED"]}" between 1 and 80 and "{col["RTNUMBER1"]}" in (?, ?, ?)', ('None', 'Unknown', '')):
    v = limit(str(int(v)))
    if v is None: continue
    for pts in lines(blob):
        # Pieces that OpenStreetMap covers stay with it.
        run = []
        for a, b in zip(pts, pts[1:]):
            x, y = (a[0] + b[0]) / 2 // G, (a[1] + b[1]) / 2 // G
            if any((x + i, y + j) in near for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if len(run) > 1: put(run, v)
                run = []
            else: run = run + [b] if run else [a, b]
        if len(run) > 1: put(run, v)
        stats['Saskatchewan'] += 1

os.makedirs(os.path.join(OUT, 'limits'), exist_ok=True)
sums, size = {}, 0
for (x, y), roads in sorted(cells.items()):
    names = sorted({v for v, _ in roads}); at = {v: i + 1 for i, v in enumerate(names)}
    r = []
    for v, p in roads:
        row = [at[v], 0, 2, *p[0]]
        for a, b in zip(p, p[1:]): row += [b[0] - a[0], b[1] - a[1]]
        r.append(row)
    data = json.dumps({'v': 1, 'n': ['', *map(str, names)], 'r': r}, separators=(',', ':')).encode()
    open(os.path.join(OUT, 'limits', f'{x}_{y}.json'), 'wb').write(data)
    sums[f'{x}_{y}'] = hashlib.sha256(data).hexdigest()[:8]; size += len(data)
json.dump(sums, open(os.path.join(OUT, 'limits.json'), 'w'), separators=(',', ':'))
print(dict(stats), len(cells), 'cells', round(size / 1e6, 1), 'MB, largest', max(os.path.getsize(p) for p in glob.glob(os.path.join(OUT, 'limits', '*.json'))) // 1000, 'kB')
