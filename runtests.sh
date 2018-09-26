#! /bin/bash
#
#	runtests.sh		WJ118
#

PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin
export PATH

LIBDIR=`dirname $0`
if [ -z "$LIBDIR" ]
then
	LIBDIR="."
fi
export LIBDIR

TMPDIR=/tmp/dmftar-testing
export TMPDIR
mkdir -p -m 750 $TMPDIR

# set the dataset to use
DATASET=${DATASET:-dataset1}
if [ ! -d "$DATASET" ]
then
	echo "error: no such dataset directory: $DATASET"
	exit 255
fi
export DATASET

# set the 'dmftar' command to run
DMFTAR=${DMFTAR:-dmftar}
export DMFTAR

echo "---------------------------------------------------------------"
echo " dmftar-testing"
echo "---------------------------------------------------------------"

# cleanup old output
if [ -d "${DATASET}.dmftar" ]
then
	echo "cleanup ${DATASET}.dmftar"
	rm -rf "${DATASET}.dmftar"
fi
if [ -d "${DATASET}.out" ]
then
	echo "cleanup ${DATASET}.out"
	rm -rf "${DATASET}.out"
fi

# run all the tests
passed=0
failed=0
n=1

for test in $LIBDIR/test*.sh
do
	printf "\x1b[33;1m[$n]\x1b[0m running $test\n"

	fname=`basename $test`
	fname=`echo $fname |sed 's/\.sh$//'`
	OUTPUT="$TMPDIR/${fname}.out"
	export OUTPUT

	$test
	if [ $? -eq 0 ]
	then
		# green
		printf "\x1b[32;1m[$n] OK\x1b[0m      $test\n"
		passed=`expr $passed + 1`
	else
		# red
		printf "\x1b[31;1m[$n] FAIL\x1b[0m    $test\n"
		failed=`expr $failed + 1`
	fi
	n=$((n + 1))
done

echo  "---------------------------------------------------------------"

if [ $failed -eq 0 ]
then
	# green
	printf "\x1b[32;1mSUCCESS\x1b[0m      $passed passed, $failed failed\n\n"
	exit 0
else
	# red
	printf "\x1b[31;1mFAIL\x1b[0m         $passed passed, $failed failed\n\n"
	exit 1
fi

# EOB
