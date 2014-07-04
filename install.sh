#! /bin/sh

PREFIX=/usr/local
echo "installing dmftar under $PREFIX"

BIN=$PREFIX/bin
SBIN=$PREFIX/sbin
LIB=$PREFIX/lib/python/dmftar

install -d -o root -g root -m 0755 $BIN
install -d -o root -g root -m 0755 $SBIN
install -d -o root -g root -m 0755 $LIB

INSTALL="install -o root -g root -m 0755"

$INSTALL scripts/dmftar $BIN
$INSTALL scripts/dmftar-server $SBIN
$INSTALL scripts/dmftar-volume-changer $SBIN

$INSTALL dmftar_main.py dmftar-server.py dmftar-volume-changer.py $SBIN

$INSTALL dmftar/*.py $LIB

# EOB
