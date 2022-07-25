#! /bin/bash
#
#   dmftar install.sh
#   Copyright 2022 SURF bv
#
#   Licensed under the Apache License, Version 2.0 (the "License");
#   you may not use this file except in compliance with the License.
#   You may obtain a copy of the License at
#
#       http://www.apache.org/licenses/LICENSE-2.0
#
#   Unless required by applicable law or agreed to in writing, software
#   distributed under the License is distributed on an "AS IS" BASIS,
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#   See the License for the specific language governing permissions and
#   limitations under the License.
#

BUILDROOT=${BUILDROOT:-}
PREFIX=${PREFIX:-/usr}

PYTHON="python3"
VIRTUALENV=""

short_usage() {
    echo "usage: install.sh [-h] [-p PYTHON] [-v VIRTUALENV]"
    exit 1
}

usage() {
    echo "usage: install.sh [-h] [-p PYTHON]"
    echo "options:"
    echo "  -p PYTHON        use specific python interpreter (default: $PYTHON)"
    echo "  -v VIRTUALENV    install into abspath virtualenv directory"
    echo
    exit 1
}

build_script() {
    local filename="$1"

    cat "scripts/$filename" \
        |sed "s?PYTHON_XXX?$PYTHON?" \
        |sed "s?VIRTUALENV_XXX?$VIRTUALENV?" \
        |sed "s?PREFIX_XXX?$PREFIX?" \
        >"build/$filename"
}

install_script() {
    local filename="$1"

    install -m 755 -u root -g root -D "build/${filename}.py" "$BUILDROOT$PREFIX/sbin/${filename}.py" || exit 1
    install -m 755 -u root -g root -D "build/$filename" "$BUILDROOT$PREFIX/bin/$filename"
}

build_man() {
    local filename="$1"

    cp "$filename" "build/$filename"        || exit 1
    gzip "build/$filename"
}

install_man() {
    local filename="${1}.gz"

    install -m 644 -u root -g root -D "build/$filename" "$BUILDROOT$PREFIX/share/man/man1/$filename"
}

install_doc() {
    local filename="$1"

    install -m 644 -u root -g root -D "build/$filename" "$BUILDROOT$PREFIX/share/doc/dmftar/$filename"
}

### main ###

if [ -z "$1" ]
then
    short_usage
fi

while getopts "hp:v:" opt
do
    case "$opt" in
        h)
            usage
            ;;
        p)
            PYTHON="$OPTARG"
            ;;
        v)
            VIRTUALENV="$OPTARG"
            ;;
        *)
            short_usage
            ;;
    esac
done
shift $((OPTIND - 1))

# check that we are currently in the source dir
if [ ! -f dmftar.1.ronn ]
then
    echo "cd: please change to the dmftar/ source directory"
    exit 1
fi

if [ ! -z "$VIRTUALENV" ]
then
    # create virtualenv
    "$PYTHON" -m venv "$VIRTUALENV"     || exit 1
    source "$VIRTUALENV/bin/activate"   || exit 1
    # switch to default (virtualenv) python3
    PYTHON="python3"
fi

pip3 install -r requirements.txt        || exit 1

"$PYTHON" -m build                      || exit 1
build_script dmftar                     || exit 1
build_script dmftar-server              || exit 1
build_script dmftar-volume-changer      || exit 1
build_man dmftar.1                      || exit 1

pip3 install .                          || exit 1
install_script dmftar                   || exit 1
install_script dmftar-server            || exit 1
install_script dmftar-volume-changer    || exit 1
install_man dmftar.1                    || exit 1
install_doc LICENSE.txt                 || exit 1

# EOB
