#!/usr/bin/env python3
"""校验 best.txt 中的入口当前是否仍可用（返回 200），剔除失效项。
只做存活判断，不做排名——排名必须来自真实的中国网络。
"""
import argparse, socket, ssl, sys
from concurrent.futures import ThreadPoolExecutor

def probe(ip, host, timeout=6, tries=2):
    for _ in range(tries):
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            ctx.set_alpn_protocols(["http/1.1"])
            s = socket.create_connection((ip, 443), timeout=timeout)
            ss = ctx.wrap_socket(s, server_hostname=host)
            ss.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            ss.settimeout(timeout)
            d = b""
            while b"\r\n\r\n" not in d:
                c = ss.recv(1024)
                if not c:
                    break
                d += c
            ss.close()
            if d.split(b"\r\n")[0].find(b" 200 ") != -1:
                return True
        except Exception:
            pass
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True, help="Worker 域名，例如 aa.example.xyz")
    ap.add_argument("--file", default="best.txt")
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()

    lines = [l.strip() for l in open(a.file) if l.strip() and not l.startswith("#")]
    ips = [l.split(":")[0] for l in lines]
    with ThreadPoolExecutor(a.workers) as ex:
        ok = list(ex.map(lambda ip: probe(ip, a.host), ips))
    keep = [l for l, good in zip(lines, ok) if good]
    drop = [l for l, good in zip(lines, ok) if not good]
    for l in drop:
        print(f"移除 {l}")
    print(f"保留 {len(keep)} / {len(lines)}")
    if keep:
        open(a.file, "w").write("\n".join(keep) + "\n")
    else:
        print("全部失效，保留原文件不覆盖")
        sys.exit(1)

if __name__ == "__main__":
    main()
