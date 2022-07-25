#! /bin/bash
#
#	build_rpm.sh
#

echo
echo "sorry, but the build_deb.sh script is broken at the moment"
echo "please see the README.md on how to install dmftar"
echo
exit 2

if [[ -z $1 ]]
then
	echo "usage: build_rpm.sh <release-tag>"
	exit 1
fi

if [[ ! -e dmftar_main.py ]]
then
	echo "error: please chdir to the source directory"
	exit 1
fi

python3 --version

CI_COMMIT_TAG=$1

# this is necessary when building by hand on the command-line
git checkout tags/$CI_COMMIT_TAG

USER_NAME=$(git config user.name)
if [ -z "$USER_NAME" ]
then
	USER_NAME=$(whoami)
fi
USER_EMAIL=$(git config user.email)
if [ -z "$USER_EMAIL" ]
then
	USER_EMAIL="${USER_NAME}@$(hostname)"
fi

VERSION=$(echo $CI_COMMIT_TAG | awk -F- '{ print $2 }')
RELEASE=$(echo $CI_COMMIT_TAG | awk -F- '{ if ($3) { print $3 } else { print 1 } }')
rpmbuild -ba dmftar.spec \
	--define "tag_version $VERSION" \
	--define "tag_release $RELEASE" \
	--define "project_url https://gitlab.com/surfsara/dmftar/" \
	--define "user_name $USER_NAME" --define "user_email $USER_EMAIL" \
	--define "_sourcedir $(pwd)" \
	--define "_topdir $(pwd)"

git checkout main

# EOB
