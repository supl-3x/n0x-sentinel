#!/bin/sh
set -eu

case "$#" in
    0) set -- ;;
    1)
        if [ "$1" != "--json" ]; then
            printf 'Usage: %s [--json]\n' "$0" >&2
            exit 2
        fi
        ;;
    *)
        printf 'Usage: %s [--json]\n' "$0" >&2
        exit 2
        ;;
esac

if [ ! -x ./sentinel ]; then
    printf 'Depuis la racine du dépôt, compilez d’abord avec make.\n' >&2
    exit 2
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 1' HUP INT TERM
data="$work/data"
baseline="$work/initial.baseline"

mkdir -p "$data/sub"
printf 'original\n' > "$data/sub/config.txt"
printf 'temporary\n' > "$data/old.txt"
printf 'unchanged\n' > "$data/keep.txt"

./sentinel init "$data" "$baseline" >&2
./sentinel scan "$data" "$baseline" >/dev/null

printf 'changed\n' > "$data/sub/config.txt"
rm -- "$data/old.txt"
printf 'new\n' > "$data/new.txt"

status=0
./sentinel scan "$data" "$baseline" "$@" || status=$?
case "$status" in
    1) exit 0 ;;
    0)
        printf 'La démonstration attendait des changements, mais aucun n’a été détecté.\n' >&2
        exit 2
        ;;
    *) exit "$status" ;;
esac
