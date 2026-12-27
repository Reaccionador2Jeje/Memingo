"""Validated project artwork, Linux icon-theme assets and native window icons.

Icon compilation never executes package code. The optional distribution
GdkPixbuf renderer is invoked in an isolated Python process, without a display.
"""
from dataclasses import dataclass
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

SIZES = (16, 24, 32, 48, 64, 96, 128, 256, 512)
MAX_BYTES = 8 * 1024 * 1024
MAX_DIMENSION = 4096
SVG_NS = "http://www.w3.org/2000/svg"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
IGNORED = {".git", ".memingo", "__pycache__", "node_modules", ".venv", "dist", ".env"}
SVG_ELEMENTS = set("svg g defs title desc path rect circle ellipse line polyline polygon text tspan "
                   "linearGradient radialGradient stop clipPath mask pattern use symbol marker".split())
LOCAL_REFERENCE = re.compile(r"#[A-Za-z_][A-Za-z0-9_.:-]*")
RENDER_DEPENDENCIES = "sudo apt install python3-gi gir1.2-gdkpixbuf-2.0 librsvg2-common"


@dataclass(frozen=True)
class Icon:
    path: Path
    data: bytes
    format: str
    dimensions: tuple | None = None


def _png_dimensions(data):
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("Invalid PNG signature")
    offset, dimensions, image, finished = 8, None, False, False
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        content = data[offset + 8:end - 4]
        if zlib.crc32(kind + content) & 0xffffffff != struct.unpack_from(">I", data, end - 4)[0]:
            raise ValueError("PNG checksum mismatch")
        if dimensions is None:
            if kind != b"IHDR" or length != 13:
                raise ValueError("Missing PNG image header")
            width, height = struct.unpack_from(">II", content)
            if not (0 < width <= MAX_DIMENSION and 0 < height <= MAX_DIMENSION):
                raise ValueError("PNG dimensions must be between 1 and 4096 pixels")
            dimensions = width, height
        elif kind == b"IHDR":
            raise ValueError("Duplicate PNG image header")
        if kind == b"IDAT":
            image = True
        if kind == b"IEND":
            finished = length == 0 and end == len(data)
            break
        offset = end
    if not image or not finished:
        raise ValueError("Incomplete PNG image")
    return dimensions


def _validate_svg(data):
    text = data.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)|<\?(?!xml\s)", text, re.I):
        raise ValueError("SVG icon must not contain DTDs, entities or processing instructions")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG icon: {exc}") from exc
    if root.tag != f"{{{SVG_NS}}}svg":
        raise ValueError("SVG icon needs an svg root with the SVG namespace")
    view = root.get("viewBox")
    if view:
        try:
            values = [float(x) for x in re.split(r"[\s,]+", view.strip())]
            if len(values) != 4 or not all(math.isfinite(v) and abs(v) <= 1e6 for v in values) or min(values[2:]) <= 0:
                raise ValueError
        except ValueError:
            raise ValueError("Invalid SVG viewBox") from None
    elif not (root.get("width") and root.get("height")):
        raise ValueError("SVG icon needs a viewBox or width and height")
    for node in root.iter():
        if not isinstance(node.tag, str) or not node.tag.startswith(f"{{{SVG_NS}}}") or node.tag.split("}", 1)[1] not in SVG_ELEMENTS:
            raise ValueError("SVG icon contains an unsupported or active element")
        for key, value in node.attrib.items():
            local = key.rsplit("}", 1)[-1].lower()
            if local.startswith("on") or local in ("base", "src") or "\\" in value or "@" in value:
                raise ValueError("SVG icon contains an unsafe attribute")
            if local == "href" and not LOCAL_REFERENCE.fullmatch(value):
                raise ValueError("SVG references must stay inside the image")
            # CSS comments/escapes can conceal external references. Only
            # fragment references are allowed in presentation attributes.
            if "/*" in value:
                raise ValueError("SVG CSS comments are not supported")
            for match in re.finditer(r"url\s*\(\s*([^)]*)\)", value, re.I):
                if not LOCAL_REFERENCE.fullmatch(match.group(1).strip().strip("'\"")):
                    raise ValueError("SVG references must stay inside the image")
            if re.search(r"url\s*\(", value, re.I) and not re.search(r"url\s*\([^)]*\)", value, re.I):
                raise ValueError("Invalid SVG reference")


def read_icon(root, relative):
    root = Path(root).resolve()
    if not isinstance(relative, str) or not relative or any(c in relative for c in "\r\n\x00\\"):
        raise ValueError("Icon must be a relative .svg or .png file inside the package")
    rel = Path(relative)
    if rel.is_absolute() or set(rel.parts) & (IGNORED | {".."}):
        raise ValueError("Icon must stay inside the package and outside build/cache directories")
    path = root / rel
    if any(p.is_symlink() for p in (path, *path.parents) if p != root and root in p.parents):
        raise ValueError("Symbolic links are not allowed in icon paths")
    if not path.is_file() or root not in path.resolve().parents:
        raise ValueError(f"Icon file not found or unsafe: {relative}")
    kind = path.suffix.lower().lstrip(".")
    if kind not in ("svg", "png"):
        raise ValueError("Supported icon formats are SVG and PNG")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Icon must be nonempty and no larger than 8 MiB")
    dimensions = None
    if kind == "png":
        dimensions = _png_dimensions(data)
    else:
        _validate_svg(data)
    return Icon(path, data, kind, dimensions)


def manifest_icon(root, metadata):
    desktop = metadata.get("desktop")
    if desktop is None:
        return None
    if not isinstance(desktop, dict):
        raise ValueError("[desktop] must be a table")
    relative = desktop.get("icon")
    return read_icon(root, relative) if relative is not None else None


def find_manifest(directory, ancestors=False):
    """Read an existing manifest without creating projects as a side effect."""
    from .mgoa import _load_toml
    root = Path(directory).resolve()
    for folder in (root, *root.parents) if ancestors else (root,):
        for filename in ("memingo.toml", "package.toml"):
            path = folder / filename
            if path.is_file():
                return folder, _load_toml(path)
    return root, {}


def app_identity(directory):
    root, metadata = find_manifest(directory, ancestors=True)
    if "desktop" not in metadata:
        return "", None, root
    name = metadata.get("package", {}).get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Invalid package name for application icon")
    return "mgoa-" + name, manifest_icon(root, metadata), root


def theme_paths(name):
    """Canonical relative paths allowed for this package's managed icons."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Invalid package name for icon")
    base = "hicolor/"
    icon_name = "mgoa-" + name
    return {f"{base}scalable/apps/{icon_name}.svg"} | {
        f"{base}{size}x{size}/apps/{icon_name}.png" for size in SIZES}


def _render(icon, sizes):
    # Pass a private, validated copy to the renderer, not the package's
    # original path (an SVG must never resolve external resources).
    python = Path("/usr/bin/python3")
    if not sys.platform.startswith("linux") or not python.is_file():
        return None
    with tempfile.TemporaryDirectory(prefix="memingo-icon-") as tmp:
        root = Path(tmp)
        source = root / ("source." + icon.format)
        source.write_bytes(icon.data)
        try:
            proc = subprocess.run([str(python), "-I", str(Path(__file__).with_name("_icon_renderer.py").resolve()),
                                   str(source), str(root), *map(str, sizes)], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Icon rasterization timed out") from exc
        if proc.returncode == 77:
            return None
        if proc.returncode:
            raise ValueError("Cannot rasterize icon: " + (proc.stderr.strip()[-400:] or "renderer failed"))
        images = {}
        for size in sizes:
            content = (root / f"{size}.png").read_bytes()
            if _png_dimensions(content) != (size, size):
                raise ValueError("Icon renderer returned incorrect dimensions")
            images[size] = content
        return images


def compile_icon(name, icon):
    """Return theme relative paths and bytes, plus any degradation warning."""
    theme_paths(name)  # validates the name
    icon_name = "mgoa-" + name
    assets = {}
    if icon.format == "svg":
        assets[f"hicolor/scalable/apps/{icon_name}.svg"] = icon.data
    images = _render(icon, SIZES)
    if images is None:
        if icon.format == "png" and icon.dimensions[0] == icon.dimensions[1] and icon.dimensions[0] in SIZES:
            images = {icon.dimensions[0]: icon.data}
        else:
            images = {}
        note = "Optional PNG icon compiler unavailable. Install: " + RENDER_DEPENDENCIES
    else:
        note = None
    for size, content in images.items():
        assets[f"hicolor/{size}x{size}/apps/{icon_name}.png"] = content
    return assets, note


def window_png(icon, size=128):
    if icon.format == "png":
        return icon.data
    images = _render(icon, (size,))
    if images is None:
        raise ValueError("SVG window icons in Tk require: " + RENDER_DEPENDENCIES)
    return images[size]


def build_icons(directory, output=None, check=False):
    root, metadata = find_manifest(directory)
    icon = manifest_icon(root, metadata)
    if not icon:
        raise ValueError("Declare [desktop].icon in memingo.toml or package.toml")
    name = metadata.get("package", {}).get("name")
    theme_paths(name)
    if check:
        return [], None
    assets, note = compile_icon(name, icon)
    output = Path(output) if output is not None else root / "dist/icons"
    # Even without a rasterizer preserve PNG artwork in the build.
    if not assets:
        assets = {"source/" + "mgoa-" + name + ".png": icon.data}
    written = []
    for relative, content in sorted(assets.items()):
        target = output / relative
        if target.is_symlink():
            raise ValueError(f"Refusing to overwrite symbolic link: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        written.append(target)
    return written, note
