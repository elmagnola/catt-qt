# Maintainer: Magnola
# Build directly from the source tree; no source tarball is required.
pkgname=catt-qt
pkgver=6.2
pkgrel=1
pkgdesc="Kirigami Chromecast GUI with integrated H.264 HLS relay"
arch=(any)
url="https://github.com/elmagnola/catt-qt"
license=(GPL-3.0-or-later)
depends=(python pyside6 catt kirigami python-pychromecast python-requests ffmpeg)
optdepends=('gpu-screen-recorder: PipeWire screen and window casting')
makedepends=()
source=()

package() {
    cd "$startdir"
    local site="$pkgdir/usr/lib/python$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')/site-packages"
    install -d "$site" "$pkgdir/usr/bin" "$pkgdir/usr/share/doc/$pkgname"

    cp -r cattqt "$site/"
    find "$site/cattqt" -name __pycache__ -type d -exec rm -rf {} +
    install -m644 README.md AGENTS.md "$pkgdir/usr/share/doc/$pkgname/"

    install -d "$pkgdir/usr/share/applications" "$pkgdir/usr/share/icons/hicolor/64x64/apps"
    printf '[Desktop Entry]\nType=Application\nName=Cast All The Things\nComment=Control GUI for Chromecast\nExec=catt-qt\nIcon=catt-qt\nTerminal=false\nCategories=AudioVideo;Network;\n' \
        > "$pkgdir/usr/share/applications/$pkgname.desktop"
    install -m644 cattqt/chromecast.png \
        "$pkgdir/usr/share/icons/hicolor/64x64/apps/$pkgname.png"

    printf '#!/usr/bin/python\nfrom cattqt import main\nmain()\n' > "$pkgdir/usr/bin/catt-qt"
    printf '#!/usr/bin/python\nfrom cattqt.relay.session import main\nraise SystemExit(main())\n' > "$pkgdir/usr/bin/catt-qt-relay"
    chmod 755 "$pkgdir/usr/bin/catt-qt" "$pkgdir/usr/bin/catt-qt-relay"
}

check() {
    cd "$startdir"
    python -m unittest discover -s tests -t .
}
