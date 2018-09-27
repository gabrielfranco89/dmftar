#! /bin/bash
#
#	test_pre_cleanup.sh
#

if [ -d "${DATASET}.dmftar" ]
then
	echo "cleanup old ${DATASET}.dmftar"
	$DMFTAR --delete-archive -f "${DATASET}.dmftar" >$OUTPUT 2>&1
	RET=$?

	grep -q error $OUTPUT
	if [ $? -eq 0 ]
	then
		echo "fail: there were errors"
		exit 1
	fi

	if [ $RET -ne 0 ]
	then
		echo "fail: exit value $RET"
	fi

	if [ -d "${DATASET}.dmftar" ]
	then
		echo "fail: directory ${DATASET}.dmftar still exists"
		exit 1
	fi
fi

if [ -d "${DATASET}.out" ]
then
	echo "cleanup ${DATASET}.out"
	rm -rf "${DATASET}.out"

	if [ -d "{$DATASET}.out" ]
	then
		echo "fail: directory ${DATASET}.out still exists"
		exit 1
	fi
fi

# EOB
