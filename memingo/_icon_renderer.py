"""Isolated GdkPixbuf icon compiler; exit 77 denotes missing optional support."""
import sys
from pathlib import Path

def main():
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
    except (ImportError, ValueError):
        return 77
    source, output = Path(sys.argv[1]), Path(sys.argv[2])
    if source.suffix == ".svg" and not any("svg" in f.get_extensions() for f in GdkPixbuf.Pixbuf.get_formats()):
        return 77
    for size in map(int, sys.argv[3:]):
        image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(source), size, size, True)
        if not image.get_has_alpha():
            image = image.add_alpha(False, 0, 0, 0)
        canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)
        canvas.fill(0)
        width, height = image.get_width(), image.get_height()
        image.copy_area(0, 0, width, height, canvas, (size-width)//2, (size-height)//2)
        canvas.savev(str(output / f"{size}.png"), "png", [], [])
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
