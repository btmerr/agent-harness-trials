#!/usr/bin/env python3
"""Small filtering CONNECT proxy for the plain arm.

Usage: python3 -I proxy.py --log FILE --port-file FILE [--allow HOST ...] [--learn]

It listens on 127.0.0.1 on a free port and writes the port number to --port-file.
It tunnels CONNECT requests to port 443 of the allowed hosts only. It refuses everything else
(other hosts, other ports, plain HTTP requests) with 403 and logs one line per request.
With --learn it allows every host and logs the names. Use that only to discover the hosts.
"""
import argparse
import asyncio
import time

args = None
log = None


def record(verdict, target):
    log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {verdict} {target}\n")
    log.flush()


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        try:
            writer.close()
        except OSError:
            pass


async def handle(reader, writer):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError):
        writer.close()
        return
    parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
    method = parts[0] if parts else ""
    target = parts[1] if len(parts) > 1 else ""
    host, _, port = target.rpartition(":")
    host = host.strip("[]").lower()
    ok = method == "CONNECT" and port == "443" and (args.learn or host in args.allow)
    if not ok:
        record("REFUSED", f"{method} {target}")
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        try:
            await writer.drain()
        except ConnectionError:
            pass
        writer.close()
        return
    try:
        up_r, up_w = await asyncio.wait_for(asyncio.open_connection(host, 443), 20)
    except (OSError, asyncio.TimeoutError) as e:
        record("UPSTREAM-ERROR", f"{target} {type(e).__name__}")
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        writer.close()
        return
    record("ALLOWED", target)
    writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await writer.drain()
    await asyncio.gather(pipe(reader, up_w), pipe(up_r, writer))


async def main():
    server = await asyncio.start_server(handle, "127.0.0.1", args.port)
    port = server.sockets[0].getsockname()[1]
    with open(args.port_file, "w") as f:
        f.write(str(port))
    record("LISTENING", f"127.0.0.1:{port} learn={args.learn} allow={','.join(sorted(args.allow))}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--port-file", required=True)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--learn", action="store_true")
    args = ap.parse_args()
    args.allow = {h.lower() for h in args.allow}
    log = open(args.log, "a")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
