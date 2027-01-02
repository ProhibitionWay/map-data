# map-data

Roads of Alberta, British Columbia and Saskatchewan as small files, one per 0.5 x 0.5 degree cell, made from open government data.

- `index.json`: the cells that exist. `roads/<x>_<y>.json`: x = floor(longitude / 0.5), y = floor(latitude / 0.5).
- Cell file: `{"v":1,"n":[names],"r":[[name, other name, kind, x0, y0, dx, dy, ...], ...]}`. Coordinates are degrees x 100000,
  then differences. Kind: 1 highway, 2 paved, 3 gravel, 4 minor / lease / resource road. A road belongs to the cell of its first point.
- Lines are simplified (3 m), and loose road ends within 25 m of another road are tied to it.
- **Worked-out road numbers:** the Alberta file has no range / township road numbers in some counties (Big Lakes, Woodlands, Greenview and others). There, straight gravel and
  paved roads within 50 m of a line of the Alberta township survey got their number from that line. Official names are never replaced. Checked: 99.5 % the same as
  the official numbers where those exist, 99 % the same as OpenStreetMap where they don't. Some can be wrong.
- `versions.json`: cell -> first 8 characters of the SHA-256 of its road file, so that a program can tell which of its saved files changed.
- `provinces.json`: map pictures of whole provinces (release files, PMTiles, zoom 0-14), with their road cells and rough outlines.
- `nicknames.json`: second names of roads (what people call them) next to the legal name, for the Grande Prairie, Peace River and Edson areas and Northeast BC:
  `road` legal name (empty: none known), `name`, `also`, `box` (south, west, north, east), `lines` (exact place: latitude, longitude, then differences, degrees x 100000), `source`.
  Read by programs, not checked by hand: some can be wrong.
- `limits/<x>_<y>.json`: posted speed limits in km/h, in the format of the road files: the name of a line is its limit. Lines are cut at the borders of the cells.
  `limits.json`: cell -> first 8 characters of the SHA-256 of its file. Only what is recorded somewhere, nothing estimated; the sign at the road counts.
- `oneway/<x>_<y>.json`: which roads are one-way: `{"v":1,"o":[[x0, y0, dx, dy, d], ...]}`. The road of the road file that starts at x0, y0 with this first step is one-way
  along its line (`d` 1) or against it (`d` -1). `oneway.json`: cell -> first 8 characters of the SHA-256 of its file. Where the source is unclear a road is left out (= both ways);
  the signs at the road count.
- `gaps/<x>_<y>.json`: roads that OpenStreetMap has and the road files above don't, in the format of the road files. `j`: places on a road of the road files where an added road joins it
  (x, y, ...); `o`: one-way roads as in `oneway/`. `gaps.json`: cell -> first 8 characters of the SHA-256 of its file. Private and closed roads, driveways, winter roads and rough tracks are left out.
- `shapes/<x>_<y>.json`: where a road of the road files (or a line of `limits/`) is drawn as straight pieces across a curve, its course from OpenStreetMap:
  `{"v":1,"s":[[x0, y0, dx, dy, xn, yn, then differences], ...]}` for the road that starts at x0, y0 with this first step and ends at xn, yn. Its two ends stay.
  `h`: `[[x0, y0, dx, dy, a, b, ...], ...]` roads that the OpenStreetMap background map draws itself: the whole road with nothing after the four, else from place a to place b.
  `shapes.json`: cell -> first 8 characters of the SHA-256 of its file.
- `build/`: the scripts that made the files. Data state: December 2026.

**No guarantee.** Roads can be missing, closed, private or wrong. Not for safety decisions, permits or load limits.

## Sources and licences

- Contains information licensed under the [Open Government Licence - Alberta](https://open.alberta.ca/licence): Access and Facility Roads.
- Contains information licensed under the [Open Government Licence - Canada](https://open.canada.ca/en/open-government-licence-canada):
  National Road Network (British Columbia), Statistics Canada; ROADSEG, OTHERROAD, RURALROAD, Ministry of Highways, Government of Saskatchewan.
- Contains information licensed under the [Open Government Licence - British Columbia](https://www2.gov.bc.ca/gov/content?id=A519A56BC2BF44E4A008B33FCF527F61):
  Forest Tenure Road Segment Lines; Energy Regulator Road Segment Permits.

- The province map pictures (release files) are extracts of the [Protomaps](https://protomaps.com) basemap:
  © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

- `nicknames.json`: most names and their lines are from © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), and the file is available under the
  [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Other names come from the public pages given as `source`.

- `limits/` and `limits.json`: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), extracts by [Geofabrik](https://download.geofabrik.de), with speeds of local roads
  from the National Road Network (Saskatchewan, [Open Government Licence - Canada](https://open.canada.ca/en/open-government-licence-canada)) where OpenStreetMap has none. These files are
  a database of their own, available under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

- `oneway/`, `oneway.json`, `gaps/`, `gaps.json`, `shapes/` and `shapes.json`: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), extracts by [Geofabrik](https://download.geofabrik.de). These files are
  a database of their own, available under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

None of these governments or projects endorses this work.
