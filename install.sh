#! /bin/sh

install -d -o root -g root -m 0755 /usr/local/bin
install -d -o root -g root -m 0755 /usr/local/sbin
install -d -o root -g root -m 0755 /usr/local/lib/python/dmftar

INSTALL="install -o root -g root -m 0755"
BIN=/usr/local/bin
SBIN=/usr/local/sbin
LIB=/usr/local/lib/python/dmftar

$INSTALL scripts/dmftar $BIN
$INSTALL scripts/dmftar-server $SBIN
$INSTALL scripts/dmftar-volume-changer $SBIN

$INSTALL dmftar_main.py dmftar-server.py dmftar-volume-changer.py $SBIN

$INSTALL dmftar/*.py $LIB

# EOB
