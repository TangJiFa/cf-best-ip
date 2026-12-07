#!/usr/bin/env python3
"""校验 best.txt 中的入口是否仍可用，剔除真正失效的项。

判定规则：
  - HTTP 200                → 存活，保留
  - 其它 HTTP 响应(403 等)   → 服务器还活着，保留（可能是 WAF/机房 IP 拦截）
  - 连接超时/拒绝/TLS 失败   → 失效，剔除（重试 2 次）
只做存活判断，不做排名——排名必须来自真实的中国网络。
"""
import argparse, socket, ssl, sys
from concurrent.futures import ThreadPoolExecutor

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

def _once(ip, host, timeout):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["http/1.1"])
    s = socket.create_connection((ip, 443), timeout=timeout)
    ss = ctx.wrap_socket(s, server_hostname=host)
    ss.sendall((f"GET / HTTP/1.1\r\nHost: {host}\r\nUser-Agent: {UA}\r\n"
                "Accept: */*\r\nConnection: close\r\n\r\n").encode())
    ss.settimeout(timeout)
    d = b""
    while b"\r\n\r\n" not in d:
        c = ss.recv(1024)
        if not c:
            break
        d += c
    ss.close()
    return d.split(b"\r\n")[0].decode(errors="replace") if d else ""

def probe(ip, host, timeout=6, tries=2):
    """返回 (存活?, 说明)。网络层失败才判死。"""
    last = ""
    for _ in range(tries):
        try:
            st = _once(ip, host, timeout)
            if not st:
                last = "空响应"
                continue
            if " 200 " in st:
                return True, st
            return True, f"{st}（服务端有响应，保留）"
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
    return False, last

def sanity(timeout=8):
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
        print(f"移除 {l}  ← {why}")
    print(f"保留 {len(keep)} / {len(lines)}")

    if not keep:
        if not sanity():
            print("环境无法访问 Cloudflare，跳过本次更新")
            sys.exit(0)
        print("所有入口网络层不可达，保留原文件不覆盖")
        sys.exit(0)

    open(a.file, "w").write("\n".join(keep) + "\n")

if __name__ == "__main__":
    main()
