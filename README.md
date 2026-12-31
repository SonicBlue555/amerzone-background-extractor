# Amerzone: The Explorer's Legacy (PC) VR Background Decoder

Pure-Python decoder and extractor for the pre-rendered Phoenix VR backgrounds
of **Amerzone: The Explorer's Legacy** (1999 PC release by Microïds / 4X
Technologies' Phoenix VR engine).  Tested with the GOG release of the original
1999 game (standard GOG installation layout).

No game data is included: you need your own copy of the original 1999 PC game
(the 2025 remake is real-time 3D and is not supported).

## Features

- **Own Phoenix VR decoder** - standard library only, runs on Windows, macOS
  and Linux; no 32-bit OpenFVR binaries, no game `dct.dll`/`fnx_vr.dll`.
- **Static VR images** -> 640x480 PNG.
- **Panoramic 360° VR images** -> 256x6144 decoded RGB strip internally;
  exported as a 2048x1536 cubemap atlas PNG (standard 4x3 cross layout, matching
  OpenFVR's `VrConverter`), or as the raw 256x6144 strip with `--raw-panos`.
- **Animation metadata** - embedded animation chunk names, frame counts and
  restart frames are parsed into the manifest (frame pixels are not decoded yet).
- **Batch extractor** - scans the installed game folder, decodes every valid
  `.vr` (multiprocessing with `--jobs`), writes PNGs plus `vrs.json` and
  `extract_log.txt`.
- **One-step launcher** - `run_amerzone.py` and the
  `Extract Amerzone Backgrounds.bat` / `.command` / `.sh` launchers pick the
  game + output folders, run extraction, scene parsing and gallery generation
  with a progress window, then optionally open `gallery.html`.  If Pillow is
  missing, extraction + scenes still run and the gallery step is skipped with a
  clear message (`pip install pillow`).
- **Scene / hotspot parsing** - `extract_scenes.py` reads the chapter LST
  scripts (plain `AMERZONE.LST` or inside PAKF `AMERZONE.pak`), TST clickable
  zone rectangles, and writes `scenes.json` with `[warp]` declarations,
  `[test]` zones, `gotowarp` scene links and resolved targets.
- **Interactive gallery** - `make_gallery.py` builds a self-contained
  `gallery.html` with chapter/type filters, thumbnails, contact sheets, scene
  state and clickable static hotspot overlays/links.  Panoramic scenes open in
  a WebGL "fake 3D" 360° viewer (drag to look around, wheel to zoom,
  double-click to reset), sampling the cubemap atlas directly; a toggle switches
  to the raw cubemap atlas and the viewer falls back to the atlas if WebGL is
  unavailable.  TST zones are drawn as highlighted angular regions in the 360°
  view: green zones with `gotowarp` links are clickable and jump to the target
  scene (hover highlights the matching sidebar zone; "Hotspots" hides overlays).
- **Robust** - skips the dummy `03VR_PUEBLO/WARP422C.VR` (3 MB repeating
  `21 04` pattern) cleanly and decodes `05VR_VILLAGEMARAIS/WARP608.VR`, a
  panorama on which OpenFVR's `VrConverter` crashes.

## Installation / Usage

Only Python 3 is required (tested on 3.12); no third-party modules.

```
python run_amerzone.py                         # dialogs: picks game + output, runs all 3 steps
python run_amerzone.py "<game folder>" <output folder> [--jobs N] [--no-gallery]
python extract_amerzone.py "<game folder>" <output folder> [--only NAME,...] [--jobs N] [--raw-panos]
python extract_scenes.py "<game folder>" <output folder>
python make_gallery.py <output folder>          # needs Pillow (pip install pillow)
```

Examples:

```
python run_amerzone.py "<game folder>" backgrounds --jobs 4
python extract_amerzone.py "<game folder>" preview --only EJECTDISK,WARP823
python extract_amerzone.py "<game folder>" raw --raw-panos
python extract_scenes.py "<game folder>" backgrounds
python make_gallery.py backgrounds              # -> backgrounds/gallery.html
```

On Windows/macOS/Linux, double-click `Extract Amerzone Backgrounds.bat` /
`.command` (or run `Extract Amerzone Backgrounds.sh`) to use the Tk dialogs.
Steps 1-2 require only Python 3; step 3 (thumbnails/contact sheets/gallery)
requires Pillow (`python -m pip install pillow`).

Output structure mirrors the game's chapter folders:

```
backgrounds/
  01VR_PHARE/*.png
  02VR_ILE/*.png
  ...
  vrs.json          # kind, dimensions, quality, animations, output path per VR
  extract_log.txt   # per-file results and summary
  scenes.json       # warps, TST zone rects, tests, gotowarp links (from extract_scenes.py)
  thumbs/           # gallery thumbnails (from make_gallery.py)
  contacts/         # per-chapter contact sheets (from make_gallery.py)
  gallery.html      # interactive gallery (from make_gallery.py)
```

`--only` matches VR basenames without the `.vr` extension (case-insensitive).
With the default cubemap output, panoramic source files are still 256x6144
internally; the 2048x1536 atlas places the six 512x512 cube faces in a 4x3
cross (Up at row 0/col 1; Left, Front, Right, Back across row 1; Down at row
2/col 1).

## Library

`amerzonelib.py` exposes the decoder:

```python
import amerzonelib as az
vr = az.decode_vr_file("path/to/file.vr")
# vr["kind"] -> "static" or "pano"
# vr["width"], vr["height"] -> 640x480 or 256x6144
# vr["rgb"] -> RGB888 bytes (top-first rows)
# vr["quality"], vr["animations"]
atlas = az.raw_to_cubemap_atlas(vr["rgb"], vr["width"], vr["height"])  # 2048x1536 RGB
```

VR file layout: `MHWK`-like little-endian VR header (`0x12FA84AB`), chunks with
32-bit ids/sizes (`0xA0B1C400` static 2D image, `0xA0B1C200` 3D panorama image,
`0xA0B1C201` animations).  Image payloads use a Huffman-coded AC symbol stream,
8-bit DC stream, JPEG-style quantisation tables and an AAN integer IDCT, YCbCr
to RGB conversion.  The 3D image stores six 512x512 cube faces as 256x256
tiles stacked vertically (Down, Left, Up, Right, Front, Back).

## Tests

```
python test_decoder.py                         # synthetic VR data (no game data)
python test_scenes.py                          # synthetic PAKF/TST/LST scene data
python test_extract.py "<path-to-Amerzone>"    # real GOG folder: inventory, hashes, scenes
```

`test_extract.py` also accepts the `AMERZONE_DIR` environment variable instead
of a CLI argument.  There is no built-in game path.

Tested on the GOG English release: **644 `.vr` files** = 230 static 640x480 +
413 panoramic + 1 invalid dummy (`WARP422C.VR`).  **All 643 valid VRs decode
with 0 errors.**  Compared against OpenFVR `VrConverter` reference PNGs for the
642 files it can convert (cubemap atlas vs cubemap atlas):
- overall mean absolute RGB error **1.41 / 255** (differences are RGB565
  dithering/rounding, not decode errors);
- static (230 files): average MAE 1.87, worst 5.50 (all pixels within 9 levels);
- panoramic (412 OpenFVR-compatible files + `WARP608.VR`): average MAE 1.16,
  worst 3.10; 99.97% of worst-case channels within 24 levels.

`WARP608.VR` has no OpenFVR reference because its `VrConverter` crashes on it;
our decoder renders it normally.  The 642 reference comparisons cover 230 static
+ 412 panoramic files.  The full 643-file decode batch with 8 worker processes
took ~272 s wall time on this machine (single-process decode sum ~2,100 s;
largest 6.5 s/image).  The complete `extract_amerzone.py --jobs 8` run wrote
643 PNGs (761 MB: 230 static + 412 OpenFVR-compatible panoramas + `WARP608.VR`)
in 275 s and skipped only the invalid `WARP422C.VR`.

Scene data tested on the same install: six chapter scripts (`01VR_PHARE` and
`05VR_VILLAGEMARAIS` have plain `AMERZONE.LST`; `02VR_ILE`, `03VR_PUEBLO`,
`04VR_FLEUVE`, `07VRTEMPLE_VOLCAN` keep `AMERZONE.LST` inside `AMERZONE.pak`).
`scan_scenes()` yields **642 chapter scenes** (545 declared by `[warp]`, 97
extra VRs with no warp entry), **1,688 TST clickable zones**, and **1,395
`gotowarp` links** of which **1,312 resolve** to a VR in the same chapter.
The 83 unresolved links are mostly virtual helper warps (`warp_affect_cursor.vr`,
64 links) and missing/cut targets.

## What is not extracted yet

- Animation frame pixels (water/torch/fire etc.) - animation metadata is parsed
  but only the base still image is rendered.
- VR v2 ("HEAD" / "STPC" / "STWP") files used by later Phoenix VR games.
- Script variables/conditions are not simulated: all `gotowarp` commands in a
  test are listed as links, without replaying `ifor`/`ifand` conditions or
  `plugin` blocks; virtual helper warps such as `warp_affect_cursor.vr` have no
  VR file and stay unresolved.
- `MTR` bitmap images / `.dat` archives - not present in this Amerzone GOG
  install (no `.mtr` files).
- Other language releases/demos are untested.

## Sources and credits

- **ScummVM** - PhoenixVR engine (`engines/phoenixvr/vr.cpp`,
  `engines/phoenixvr/dct_tables.h`), FourXM DCT helpers (`video/4xm_utils.cpp`)
  and canonical Huffman decoder (`common/compression/huffman.h`, based on
  xoreos) were the reference for the VR format, DCT, Huffman and IDCT code:
  <https://github.com/scummvm/scummvm> (GPL-3.0).
- **OpenFVR / OpenPhoenix** by Alys-Elica - Phoenix VR format documentation and
  `VrConverter` used for format cross-checking and reference PNGs:
  <https://github.com/Alys-Elica/OpenFVR>,
  <https://github.com/Alys-Elica/OpenPhoenix> (OpenPhoenix MIT).
- Amerzone: The Explorer's Legacy and Myst are trademarks of their respective
  owners; this project is not affiliated with or endorsed by Microïds or
  Cyan Worlds.  No game assets are included.

## License

GPL-3.0 - see [LICENSE](LICENSE).
