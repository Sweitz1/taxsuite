#!/bin/sh
# Builds dist/taxsuite-stack_<ver>_all.deb and dist/taxsuite_<ver>_all.deb
set -eu
cd "$(dirname "$0")"
VERSION=$(python3 -I -c "import re;print(re.search(r'__version__ = \"(.+)\"', open('src/taxsuite/__init__.py').read())[1])")
BUILD=build
rm -rf "$BUILD"
mkdir -p "$BUILD" dist

# ---- taxsuite-stack: system requirements only ----
S="$BUILD/taxsuite-stack"
mkdir -p "$S/DEBIAN" "$S/usr/share/doc/taxsuite-stack"
sed "s/@VERSION@/$VERSION/" packaging/taxsuite-stack/control > "$S/DEBIAN/control"
cp packaging/copyright "$S/usr/share/doc/taxsuite-stack/copyright"

# ---- taxsuite: the suite itself ----
T="$BUILD/taxsuite"
mkdir -p "$T/DEBIAN" "$T/usr/bin" "$T/usr/lib/taxsuite" "$T/usr/share/taxsuite/compose" \
  "$T/usr/lib/systemd/system" "$T/usr/share/applications" "$T/usr/share/icons/hicolor/scalable/apps" \
  "$T/usr/share/doc/taxsuite"
sed "s/@VERSION@/$VERSION/" packaging/taxsuite/control > "$T/DEBIAN/control"
for f in postinst prerm postrm; do install -m 755 "packaging/taxsuite/$f" "$T/DEBIAN/$f"; done
install -m 755 share/taxsuite-bin "$T/usr/bin/taxsuite"
install -m 755 share/taxsuite-helper "$T/usr/lib/taxsuite/taxsuite-helper"
mkdir -p "$T/etc/sudoers.d"
install -m 440 share/sudoers-taxsuite "$T/etc/sudoers.d/taxsuite"
install -m 644 packaging/taxsuite/conffiles "$T/DEBIAN/conffiles"
mkdir -p "$T/usr/lib/taxsuite/taxsuite"
install -m 644 src/taxsuite/*.py "$T/usr/lib/taxsuite/taxsuite/"
install -m 644 share/compose/docker-compose.yml "$T/usr/share/taxsuite/compose/"
for d in share/hermes-skills/taxsuite/*/; do
  install -D -m 644 "$d/SKILL.md" "$T/usr/share/taxsuite/hermes-skills/taxsuite/$(basename "$d")/SKILL.md"
done
python3 -I -c "import sys; sys.path.insert(0, 'src'); from taxsuite import vault; print(\"PAPERLESS_FILENAME_FORMAT='\" + vault.paperless_filename_format() + \"'\")" > "$BUILD/fmt"
cat packaging/paperless.env "$BUILD/fmt" > "$T/usr/share/taxsuite/compose/paperless.env"
chmod 644 "$T/usr/share/taxsuite/compose/paperless.env"
install -m 644 share/systemd/taxsuite-panel@.service share/systemd/taxsuite-backup@.service share/systemd/taxsuite-backup@.timer "$T/usr/lib/systemd/system/"
install -m 644 share/desktop/taxsuite.desktop "$T/usr/share/applications/"
install -m 644 share/desktop/taxsuite.svg "$T/usr/share/icons/hicolor/scalable/apps/"
cp packaging/copyright "$T/usr/share/doc/taxsuite/copyright"

for p in taxsuite-stack taxsuite; do
  dpkg-deb --root-owner-group -Zxz --build "$BUILD/$p" "dist/${p}_${VERSION}_all.deb"
done
( cd dist && sha256sum taxsuite-stack_"$VERSION"_all.deb taxsuite_"$VERSION"_all.deb > SHA256SUMS )
ls -l dist
