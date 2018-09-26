#! /bin/bash
#
#	test_create.sh
#

if [ ! -d "$DATASET" ]
then
	echo "fail: dataset $DATASET not found"
	exit 1
fi

$DMFTAR -c -L 200M -f "${DATASET}.dmftar" "$DATASET" >$OUTPUT 2>&1
RET=$?

if [ $RET -ne 0 ]
then
	echo "fail: dmftar exited with exit value $RET"
	exit 1
fi

if [ ! -d "${DATASET}.dmftar" ]
then
	echo "fail: no such directory: ${DATASET}.dmftar"
	exit 1
fi

if [ ! -d "${DATASET}.dmftar/0000" ]
then
	echo "fail: no such directory: ${DATASET}.dmftar/0000"
	exit 1
fi

grep -q error $OUTPUT
if [ $? -ne 1 ]
then
	echo "fail: there were errors in the output"
	exit 1
fi

LAST_VOLUME=$(grep volume $OUTPUT |tail -1 |cut -d\# -f2)

if [ $LAST_VOLUME -lt 4 ]
then
	echo "fail: not enough volumes were created?"
	exit 1
fi

VOLUME="${DATASET}.dmftar/0000/${DATASET}.dmftar.tar-$LAST_VOLUME"
if [ ! -f "$VOLUME" ]
then
	echo "fail: volume file does not exist"
	exit 1
fi
if [ ! -f "${VOLUME}.idx" ]
then
	echo "fail: index file does not exist"
	exit 1
fi
if [ ! -f "${VOLUME}.chksum" ]
then
	echo "fail: checksum file does not exist"
	exit 1
fi

# EOB
