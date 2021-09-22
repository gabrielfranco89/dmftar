#! /bin/bash

if [ ! -f dmftar_main.py ]
then
	echo "error: please chdir to the dmftar/ toplevel source directory"
	exit 1
fi

MYPYPATH=$(pwd)/stubs
export MYPYPATH
PYTHONPATH=$(pwd)/dmftar
export PYTHONPATH

if [ ! -z "$@" ]
then
	set -e
	flake8 "$@"
	#mypy --ignore-missing-imports "$@"
	mypy "$@"
	pylint --rcfile .pylintrc "$@"
	vulture "$@"
	exit 0
fi

if [ -z "$GITLAB_CI" ]
then
	set -x
else
	###set -x -e
	set -x
fi

for f in dmftar/*.py
do
	flake8 $f
	mypy $f
	pylint --rcfile .pylintrc $f

	# vulture reports many false positives for modules,
	# so it's commented here
	#vulture $f
done

for f in dmftar_main.py dmftar-volume-changer.py dmftar-server.py test_dmftar.py
do
	flake8 $f
	mypy $f
	pylint --rcfile .pylintrc $f

	# vulture typically reports some false positives
	# so don't let the automated CI pipeline quit on that
	if [ -z "$GITLAB_CI" ]
	then
		vulture $f
	fi
done

# EOB
