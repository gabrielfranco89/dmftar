#! /bin/bash
#
#	test_python3.sh
#

PYTHON=$(command -v python3)

if [[ -z $PYTHON ]]
then
	echo "fail: python3 command not found"
	exit 1
fi

exit 0

# EOB
