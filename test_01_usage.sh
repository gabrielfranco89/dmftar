#! /bin/sh
#
#	test_usage.sh
#

$DMFTAR >$OUTPUT
if [ $? -ne 1 ]
then
	echo "fail: invalid exit status"
	exit 1
fi

LINES=`wc -l $OUTPUT |awk '{ print $1 }'`
if [ $LINES -lt 3 ]
then
	echo "fail: invalid output lines"
	exit 1
fi

HAVE_USAGE=`grep ^usage: $OUTPUT`
if [ -z "$HAVE_USAGE" ]
then
	echo "fail: missing usage line"
	exit 1
fi

HAVE_PROGNAME=`grep dmftar $OUTPUT`
if [ -z "$HAVE_PROGNAME" ]
then
	echo "fail: missing progname"
	exit 1
fi

exit 0

# EOB
