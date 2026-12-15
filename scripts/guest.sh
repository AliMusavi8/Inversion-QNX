#!/bin/sh
# Runs only in the isolated Quick Start guest, in a private temporary directory.
set -eu
n=$1
first=$2
deadline=$3
shift 3
uname -a
for f in inversion inversiond; do
    curl -fsS --max-time 15 "tftp://10.0.2.2/$f" -o "$f"
    chmod +x "$f"
    openssl dgst -sha256 "$f"
done
if ./inversion --pi -n 0 >/dev/null 2>&1; then exit 1; fi
if ./inversion --bad >/dev/null 2>&1; then exit 1; fi
if ./inversion --pi --control-us 20001 >/dev/null 2>&1; then exit 1; fi
if ./inversion --pi --deadline-us 99 >/dev/null 2>&1; then exit 1; fi
echo 'PASS invalid arguments rejected'
sudo -n ./inversiond "$PWD/latest" &
waitfor /dev/inversion 5
printf 'first report\n' > latest
exec 3</dev/inversion
dd bs=1 count=6 <&3 > partial 2>/dev/null
printf 'new report\n' > next
mv next latest
cat <&3 >> partial
exec 3<&-
printf 'first report\n' > expected
cmp expected partial
cmp latest /dev/inversion
if (echo bad > /dev/inversion) 2>/dev/null; then exit 1; fi
echo 'PASS /dev/inversion read-only, partial reads and snapshot replacement'
for control in "$first" "$@"; do
    echo "BEGIN POINT $control"
    for mode in no-pi pi; do
        echo "$ ./inversion --$mode -n $n --control-us $control --deadline-us $deadline --csv $mode.csv --report latest"
        ./inversion "--$mode" -n "$n" --control-us "$control" --deadline-us "$deadline" --csv "$mode.csv" --report latest > actual
        cmp actual /dev/inversion
        echo 'PASS /dev/inversion matches stdout'
        echo "$ cat /dev/inversion"
        echo "BEGIN $mode.txt"
        cat /dev/inversion
        echo "END $mode.txt"
    done
    for mode in no-pi pi; do
        echo "BEGIN $mode.csv"
        cat "$mode.csv"
        echo "END $mode.csv"
    done
done
