#! /bin/bash
#
#	generate_small_dataset.sh	WJ118
#

PATH=/bin:/usr/bin:/sbin:/usr/sbin

LIBDIR=`dirname $0`
if [ -z "$LIBDIR" ]
then
	LIBDIR="."
fi

. $LIBDIR/generate_lib.sh

if [ -z "$GENERATE_LIB_SH" ]
then
	echo
	echo "error: generate_lib.sh not found, aborting"
	echo
	exit -1
fi

# set params

# number of dirs
NUM_TOP_DIRS=1
NUM_SUB_DIRS=2
DIR_DEPTH=4

# number of generated files per type per dir
NUM_LARGE=0
NUM_MEDIUM=1
NUM_SMALL=2

# sizes * GB, MB, KB
LARGE_SIZE=1
MEDIUM_SIZE=16
SMALL_SIZE=256

###

if [ ! -z "$1" ]
then
	BASEDIR="$1"
else
	BASEDIR="."
fi

NUM=1
DESTDIR="$BASEDIR/dataset$NUM"

while [ -e $DESTDIR ]
do
	NUM=$((NUM + 1))
	DESTDIR="$BASEDIR/dataset$NUM"
done
echo "writing $DESTDIR"

mkdir -p $DESTDIR
cd $DESTDIR
if [ $? -ne 0 ]
then
	echo "error: failed to chdir $DESTDIR"
	exit -1
fi

generate_data

# EOB
