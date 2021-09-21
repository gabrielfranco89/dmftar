#! /bin/bash

set -e

if [ ! -z "$@" ]
then
	set -e
	flake8 "$@"
	#MYPY_PATH=lib/python mypy --ignore-missing-imports "$@"
	MYPY_PATH=lib/python mypy "$@"
	PYTHONPATH=lib/python pylint --rcfile .pylintrc "$@"
	vulture "$@"
	exit 0
fi

if [ -z "$GITLAB_CI" ]
then
	set -x
else
	set -x -e
fi

for f in dmftar/*.py
do
	flake8 $f
	MYPY_PATH=lib/python mypy $f
	PYTHONPATH=lib/python pylint --rcfile .pylintrc $f

	# vulture reports many false positives for modules,
	# so it's commented here
	#vulture $f
done

for f in dmftar_main.py dmftar-volume-changer.py dmftar-server.py test_dmftar.py
do
	flake8 $f
	MYPY_PATH=lib/python mypy $f
	PYTHONPATH=lib/python pylint --rcfile .pylintrc $f

	# vulture typically reports some false positives
	# so don't let the automated CI pipeline quit on that
	if [ -z "$GITLAB_CI" ]
	then
		vulture $f
	fi
done

# EOB
