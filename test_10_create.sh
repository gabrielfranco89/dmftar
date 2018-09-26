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


test_volume() {
	# $1 is volume number
	if [ $1 -le 1 ]
	then
		VOL_EXT=""
	else
		# append volume number
		VOL_EXT="-$1"
	fi

	VOLUME="${DATASET}.dmftar/0000/${DATASET}.dmftar.tar$VOL_EXT"

	if [ ! -f "$VOLUME" ]
	then
		echo "fail: missing volume: $VOLUME"
		# simply abort here
		exit 1
	fi
	if [ ! -f "${VOLUME}.idx" ]
	then
		echo "fail: missing volume index: ${VOLUME}.idx"
		# simply abort here
		exit 1
	fi
	if [ ! -f "${VOLUME}.chksum" ]
	then
		echo "fail: missing volume checksum: ${VOLUME}.chksum"
		# simply abort here
		exit 1
	fi
}

i=1
while [ $i -le $LAST_VOLUME ]
do
	test_volume $i
	i=$((i + 1))
done

# EOB
