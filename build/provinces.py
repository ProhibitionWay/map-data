# provinces.json: the province downloads (release files), with the road cells and the outline of each.
# usage: provinces.py <folder with ab|bc|sk.pmtiles> <outlines.json> <release tag> <date>   (run in the repository folder)
import sys, json, hashlib, os
folder, outlines, tag, made = sys.argv[1:5]
R = json.load(open(outlines)); index = json.load(open('index.json')); out = {}
def inside(x, y, o):
    r = False
    for (ax, ay), (bx, by) in zip(o, o[1:] + o[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax: r = not r
    return r
for p, o in R.items():
    f = f'{folder}/{p}.pmtiles'; h = hashlib.sha256()
    with open(f, 'rb') as s:
        while b := s.read(1 << 22): h.update(b)
    cells = []
    for c in index:
        x, y = map(int, c.split('_'))
        if any(inside(x / 2 + i / 8, y / 2 + j / 8, o) for i in range(5) for j in range(5)): cells.append(c)
    out[p] = {'url': f'https://github.com/ProhibitionWay/map-data/releases/download/{tag}/{p}.pmtiles', 'bytes': os.path.getsize(f),
              'sha256': h.hexdigest(), 'made': made, 'cells': cells, 'outline': [[la, lo] for lo, la in o]}
    print(p, len(cells), 'cells', sum(os.path.getsize(f'roads/{c}.json') for c in cells) // 10**6, 'MB roads')
json.dump({'v': 1, 'provinces': out}, open('provinces.json', 'w'), separators=(',', ':'))
