#!/usr/bin/env sh
set -eu

REPO="Reaccionador2Jeje/Memingo"
BRANCH="${MEMINGO_BRANCH:-v1-runtime}"
ARCHIVE_URL="https://github.com/${REPO}/archive/refs/heads/${BRANCH}.tar.gz"

info() { printf '[Memingo] %s\n' "$*"; }
die() { printf '[Memingo] ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Linux" ] || [ "$(uname -s)" = "Darwin" ] || die "Este instalador admite Linux y macOS."
command -v tar >/dev/null 2>&1 || die "Falta tar."
command -v python3 >/dev/null 2>&1 || die "Falta Python 3.10+. Instálalo y vuelve a ejecutar el instalador."
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' || die "Memingo necesita Python 3.10 o superior."

TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/memingo-install.XXXXXX")
trap 'rm -rf "$TMP_DIR"' EXIT HUP INT TERM
ARCHIVE="$TMP_DIR/memingo.tar.gz"
SOURCE_DIR="$TMP_DIR/source"

info "Descargando Memingo desde GitHub..."
if command -v curl >/dev/null 2>&1; then
  curl -fL --retry 3 "$ARCHIVE_URL" -o "$ARCHIVE"
elif command -v wget >/dev/null 2>&1; then
  wget -q --tries=3 "$ARCHIVE_URL" -O "$ARCHIVE"
else
  die "Instala curl o wget y vuelve a intentarlo."
fi

mkdir -p "$SOURCE_DIR"
tar -xzf "$ARCHIVE" -C "$SOURCE_DIR" --strip-components=1
[ -f "$SOURCE_DIR/scripts/install.sh" ] || die "El archivo descargado no contiene el instalador oficial."

info "Ejecutando el instalador oficial de Memingo..."
sh "$SOURCE_DIR/scripts/install.sh"

info "Instalación finalizada."
info "Si los comandos no aparecen, ejecuta: export PATH=\"\$HOME/.local/bin:\$PATH\""
info "Después prueba: memingo --version && mgoa --version"

