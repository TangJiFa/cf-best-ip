#!/usr/bin/env python3
"""校验 best.txt 中的入口当前是否仍可用（返回 200），剔除失效项。
只做存活判断，不做排名——排名必须来自真实的中国网络。
"""
import argparse, socket, ssl, sys, traceback
from concurrent.futures import ThreadPoolExecutor

def _once(ip, host, timeout):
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
    status = d.split(b"\r\n")[0].decode(errors="replace") if d else "(无响应)"
    return status

def probe(ip, host, timeout=6, tries=2):
    last = ""
    for _ in range(tries):
        try:
            st = _once(ip, host, timeout)
            if " 200 " in st:
                return True, st
            last = st
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
    return False, last

def sanity(timeout=8):
    """确认运行环境本身能连 Cloudflare（排除 runner 网络问题）"""
    try:
        ctx = ssl.create_default_context()
        s = socket.create_connection(("1.1.1.1", 443), timeout=timeout)
        ctx.wrap_socket(s, server_hostname="cloudflare.com")
        return True
    except Exception:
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
        results = list(ex.map(lambda ip: probe(ip, a.host), ips))

    keep = [l for l, (ok, _) in zip(lines, results) if ok]
    drop = [(l, why) for l, (ok, why) in zip(lines, results) if not ok]

    for l, why in drop:
        print(f"FAIL {l}  ← {why}")
    print(f"保留 {len(keep)} / {len(lines)}")

    if not keep:
        if not sanity():
            print("环境无法访问 Cloudflare（可能是 runner 网络问题），跳过本次更新")
            sys.exit(0)
        print("所有入口失效，保留原文件不覆盖")
        sys.exit(0)

    open(a.file, "w").write("\n".join(keep) + "\n")

if __name__ == "__main__":
    main()
