#!/usr/bin/env python3
"""One-step launcher for the Amerzone: The Explorer's Legacy (1999 PC) extractor.

Usage:
    python run_amerzone.py                         # dialogs: pick game + output folders
    python run_amerzone.py <game_folder> <output_folder> [--jobs N] [--no-gallery]
    python run_amerzone.py --gui [--jobs N]        # force dialogs

Runs the three steps automatically:
  1. extract_amerzone.extract()  - decode all VR files to PNG + vrs.json
  2. extract_scenes.extract_scenes() - LST/PAK/TST scene + hotspot + link metadata
  3. make_gallery.build_gallery() - thumbnails, contact sheets and gallery.html
     (step 3 needs Pillow: pip install pillow; steps 1-2 use only the standard library)
"""
import importlib.util
import os
import sys
import time
import webbrowser

TITLE = "Amerzone Background Extractor"

import extract_amerzone
import extract_scenes


def have_pillow():
    return importlib.util.find_spec("PIL") is not None


def run_pipeline(game_dir, out_dir, jobs=None, progress=None, make_gallery=True):
    """Run extraction -> scenes -> gallery. Returns a summary dict.

    progress, when given, is called as progress(phase, done, total, text).
    """
    game_dir = os.path.abspath(game_dir)
    out_dir = os.path.abspath(out_dir)

    def report(phase, done, total, text):
        if progress is not None:
            try:
                progress(phase, done, total, text)
            except Exception:
                pass

    if not os.path.isdir(game_dir):
        raise ValueError("game folder not found: %s" % game_dir)
    report("extract", 0, 0, "scanning VR files...")

    def on_extract(i, total, res):
        report("extract", i, total, res.get("source", ""))

    t0 = time.time()
    ok, skipped, log_path = extract_amerzone.extract(
        game_dir, out_dir, jobs=jobs, quiet=True, progress=on_extract)
    report("scenes", 0, 0, "parsing scripts, TST zones and links...")
    scene_data, scene_path, _scene_secs = extract_scenes.extract_scenes(game_dir, out_dir)
    links = [lk for s in scene_data["scenes"] for lk in s["links"]]
    gallery_path = None
    gallery_error = None
    if make_gallery:
        report("gallery", 0, 0, "building thumbnails, contact sheets and gallery...")
        try:
            import make_gallery as gallery
            gallery_path = gallery.build_gallery(out_dir)
        except Exception as e:
            gallery_error = str(e)
    return {
        "extracted": ok,
        "skipped": skipped,
        "log": log_path,
        "scenes": len(scene_data["scenes"]),
        "zones": sum(len(s["zones"]) for s in scene_data["scenes"]),
        "links": len(links),
        "resolved_links": sum(1 for lk in links if lk["scene"]),
        "gallery": gallery_path,
        "gallery_error": gallery_error,
        "out_dir": out_dir,
        "seconds": round(time.time() - t0, 1),
    }


def _message(text, error=False):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        try:
            (messagebox.showerror if error else messagebox.showinfo)(TITLE, text)
        finally:
            root.destroy()
    except Exception:
        print(text)


def _ask_yes_no(title, text):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        try:
            return bool(messagebox.askyesno(title, text))
        finally:
            root.destroy()
    except Exception:
        return True


def _ask_paths():
    import tkinter as tk
    from tkinter import filedialog, ttk
    root = tk.Tk()
    root.title(TITLE)
    root.resizable(False, False)
    choice = {"src": None}
    ttk.Label(root, text="Select your installed Amerzone: The Explorer's Legacy (1999 PC) game folder:",
              padding=(14, 10, 14, 6)).pack()
    row = ttk.Frame(root, padding=(14, 0, 14, 12))
    row.pack()

    def pick_game():
        p = filedialog.askdirectory(parent=root, title="Select the installed Amerzone game folder")
        if p:
            choice["src"] = p
            root.quit()

    ttk.Button(row, text="Game folder...", command=pick_game).pack(side="left", padx=4)
    ttk.Button(row, text="Cancel", command=root.quit).pack(side="left", padx=4)
    root.mainloop()
    src = choice["src"]
    if not src:
        root.destroy()
        return None, None
    out = filedialog.askdirectory(parent=root, title="Select the output folder for backgrounds and gallery")
    root.destroy()
    if not out:
        return None, None
    return src, out


def _progress_ui():
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title(TITLE)
    root.resizable(False, False)
    label = ttk.Label(root, text="Starting...", padding=(14, 10))
    label.pack()
    bar = ttk.Progressbar(root, maximum=1, length=420, mode="determinate")
    bar.pack(padx=14, pady=(0, 14))

    def progress(phase, done, total, text):
        if phase == "extract" and total:
            bar["mode"] = "determinate"
            bar["maximum"] = max(total, 1)
            bar["value"] = done
            label.config(text="Extracting VR backgrounds: %d / %d  (%s)" % (done, total, text))
        elif phase == "extract":
            label.config(text="Extracting VR backgrounds...")
        elif phase == "scenes":
            label.config(text="Parsing scripts, TST zones and links...")
        elif phase == "gallery":
            label.config(text="Building thumbnails, contact sheets and gallery...")
        try:
            root.update()
        except Exception:
            pass

    return root, progress


def _run_gui(jobs=None):
    game_dir, out_dir = _ask_paths()
    if not game_dir or not out_dir:
        return 0
    make_gallery = True
    if not have_pillow():
        make_gallery = _ask_yes_no(
            "Pillow not installed",
            "Pillow is needed to create thumbnails and gallery.html.\n\n"
            "Install it with:\n    python -m pip install pillow\n\n"
            "Continue extracting backgrounds and scenes without the gallery?")
    try:
        root, progress = _progress_ui()
    except Exception:
        root, progress = None, None
    try:
        res = run_pipeline(game_dir, out_dir, jobs=jobs, progress=progress,
                           make_gallery=make_gallery)
    except Exception as e:
        if root is not None:
            root.destroy()
        _message("Extraction failed:\n%s" % e, error=True)
        return 1
    if root is not None:
        root.destroy()
    lines = [
        "Extracted %d VR backgrounds (%d skipped)" % (res["extracted"], res["skipped"]),
        "Scenes: %d  -  clickable zones: %d  -  links: %d (%d resolved)" % (
            res["scenes"], res["zones"], res["links"], res["resolved_links"]),
        "Output: %s" % res["out_dir"],
        "Elapsed: %.1f s" % res["seconds"],
    ]
    if res["gallery"]:
        lines.append("Gallery: %s" % res["gallery"])
    elif res["gallery_error"]:
        lines.append("Gallery not built: %s" % res["gallery_error"])
    _message("\n".join(lines))
    if res["gallery"]:
        if _ask_yes_no("Open gallery", "Open the gallery now in your browser?"):
            try:
                webbrowser.open("file:///" + os.path.abspath(res["gallery"]).replace("\\", "/"))
            except Exception:
                pass
    return 0


def main(argv):
    args = []
    jobs = None
    force_gui = False
    no_gallery = False
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--gui":
            force_gui = True
        elif a == "--no-gallery":
            no_gallery = True
        elif a == "--jobs" and i + 1 < len(argv):
            try:
                jobs = int(argv[i + 1])
            except ValueError:
                print("Invalid --jobs value")
                return 1
            i += 2
            continue
        elif a.startswith("--jobs="):
            try:
                jobs = int(a.split("=", 1)[1])
            except ValueError:
                print("Invalid --jobs value")
                return 1
        elif a.startswith("--"):
            print("Unknown option: %s" % a)
            print(__doc__)
            return 1
        else:
            args.append(a)
        i += 1
    if force_gui or not args:
        if len(args) > 2:
            print(__doc__)
            return 1
        try:
            return _run_gui(jobs=jobs)
        except Exception as e:
            print("Cannot open dialogs (%s); pass <game_folder> <output_folder>." % e)
            print(__doc__)
            return 1
    if len(args) != 2:
        print(__doc__)
        return 1
    game_dir, out_dir = args
    if not os.path.isdir(game_dir):
        print("Error: game folder not found: %s" % game_dir)
        return 1
    make_gallery = not no_gallery
    if make_gallery and not have_pillow():
        print("Warning: Pillow is not installed; skipping gallery (pip install pillow).")
        make_gallery = False
    try:
        res = run_pipeline(game_dir, out_dir, jobs=jobs, make_gallery=make_gallery)
    except Exception as e:
        print("Error: %s" % e)
        return 1
    print("extracted %d VR files (%d skipped) -> %s" % (res["extracted"], res["skipped"], res["out_dir"]))
    print("scenes %d, zones %d, links %d (%d resolved)" % (
        res["scenes"], res["zones"], res["links"], res["resolved_links"]))
    if res["gallery"]:
        print("gallery:", res["gallery"])
    elif res["gallery_error"]:
        print("gallery not built:", res["gallery_error"])
    print("elapsed %.1f s" % res["seconds"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
