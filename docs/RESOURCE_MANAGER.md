# Reading the latest Inversion report on QNX 8.0

Run one instance of `inversiond` in the guest. Pass the same regular file path
the runner uses for its latest UTF-8 report. For example, if the runner
publishes `latest.txt` in the current directory, start the server with

```sh
./inversiond "$PWD/latest.txt"
```

The server stays in the foreground. From another guest shell, run
`cat /dev/inversion` after each scenario. Stop the server with Ctrl-C.
The device registration disappears when the process exits.

Use root on the demo image. On a restricted image the server needs
`PROCMGR_AID_PUBLIC_CHANNEL` to create a public dispatch channel,
`PROCMGR_AID_PATHSPACE` to register the device, permission to read the
report, and any corresponding security policy grants. Clients need access
to the channel. The character device has mode `0444` and rejects write opens
even for root. Its contents are public to readers with device access.

Use a trusted directory writable only by the publisher or administrator.
Supply a local regular file, never the device itself or an alias of it.
The single dispatch thread performs synchronous file I/O and cannot serve
a request to itself. The final path component must not be a symlink.

## Snapshot semantics

The runner writes and closes a temporary file in the same directory, then
renames it over the published path outside the timing loop. Editing the
published file in place breaks the snapshot guarantee.

Each device open pins one report descriptor in a QNX open control block.
Sequential reads return up to 8192 bytes at a time and then EOF. A reader
already at EOF must reopen to see a new run. The server returns bytes
unchanged and performs no analysis. Each open consumes one backing file
descriptor until the last associated client descriptor closes.

The server can start before the first run. If the file is missing at open,
the read reports `ENOENT`. Other file errors also reach the reader. Correct
the path or permissions and reopen the device. If startup fails, check the
reported dispatch or attachment error and the guest abilities above.

## Check partial reads and replacement

Use a scratch directory with no runner and no other server active. Start
the server in that directory as above, then run these commands there in
a second shell.

```sh
printf 'first report\n' > latest.txt
exec 3</dev/inversion
dd bs=1 count=6 <&3
printf 'second report\n' > next.txt
mv next.txt latest.txt
cat <&3
exec 3<&-
cat /dev/inversion
```

Ignoring `dd` statistics, the two reads from descriptor 3 should produce
`first ` and `report` followed by a newline. The fresh open should print
`second report`.
