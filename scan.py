#!/usr/bin/env python3
"""
CF 优选扫描 —— 为你的 Cloudflare Worker 生成「本机网络实测」的入口 IP 列表。
用法:
  python3 scan.py --host aa.17972933.xyz
  python3 scan.py --host aa.17972933.xyz --speed 12 --out best.txt
输出格式与你面板里的「自定义优选」一致: IP:443#LAX [4.2M]
"""
import argparse, concurrent.futures as cf, random, re, socket, ssl, subprocess, time

RANGES3 = ["104.16.", "104.17.", "104.18.", "104.19.", "104.20.", "104.21.", "104.22.", "104.23.",
           "104.24.", "104.25.", "104.26.", "104.27.", "172.64.", "172.65.", "172.66.", "172.67.",
           "172.68.", "172.69.", "172.70.", "172.71.", "162.159.", "141.101.", "188.114.",
           "103.21.244.", "103.22.200.", "103.31.4.", "190.93.240.", "198.41.128.", "173.245.48.",
           "108.162.192.", "131.0.72."]

def gen(n_per=8, seed=2026):
    random.seed(seed); out = []
    for g in RANGES3:
        if g.count(".") == 3:
            out += [g + str(random.randint(1, 254)) for _ in range(n_per)]
        else:
            out += [g + f"{random.randint(0,255)}.{random.randint(1,254)}" for _ in range(n_per)]
    return list(dict.fromkeys(out))

def probe(ip, host, timeout=2.5):
    t0 = time.time()
    try:
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        ctx.set_alpn_protocols(["http/1.1"])
        s = socket.create_connection((ip, 443), timeout=timeout)
        ss = ctx.wrap_socket(s, server_hostname=host)
        hs = time.time() - t0
        ss.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        ss.settimeout(timeout); d = b""
        while b"\r\n\r\n" not in d:
            c = ss.recv(1024)
            if not c: break
            d += c
        ss.close()
        if b" 200 " not in d.split(b"\r\n")[0]: return None
        m = re.search(rb"cf-ray: [0-9a-f]+-([A-Z]+)", d, re.I)
        return (ip, round(hs, 3), m.group(1).decode() if m else "CF")
    except Exception:
        return None

def speed(ip, mb=2, timeout=8):
    try:
        r = subprocess.run(["curl", "-sS", "-m", str(timeout), "--resolve", f"speed.cloudflare.com:443:{ip}",
                            "-o", "/dev/null", "-w", "%{speed_download}",
                            f"https://speed.cloudflare.com/__down?bytes={mb*1000000}"],
                           capture_output=True, text=True)
        return float(r.stdout or 0) / 125000.0   # Mbps
    except Exception:
        return 0.0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--n-per", type=int, default=8)
    ap.add_argument("--speed", type=int, default=10, help="对前 N 个做下载测速")
    ap.add_argument("--out", default="best.txt")
    a = ap.parse_args()
    cand = gen(a.n_per)
    print(f"候选 {len(cand)} 个，开始测 TLS 握手…")
    with cf.ThreadPoolExecutor(60) as ex:
        res = [r for r in ex.map(lambda ip: probe(ip, a.host), cand) if r]
    res.sort(key=lambda r: r[1])
    print(f"可用 {len(res)} 个")
    top = res[:a.speed]
    with cf.ThreadPoolExecutor(6) as ex:
        mb = list(ex.map(lambda r: speed(r[0]), top))
    rows = [(r[0], r[2], r[1], m) for r, m in zip(top, mb)]
    rows.sort(key=lambda x: -x[3])
    keep = [r for r in rows if r[3] >= 1.0] or rows
    with open(a.out, "w") as f:
        for ip, colo, hs, m in keep:
            f.write(f"{ip}:443#{colo} [{m:.1f}M]\n")
    print(f"已写入 {a.out}:")
    for ip, colo, hs, m in keep:
        print(f"  {ip:16} {colo:4} 握手{hs}s  {m:.1f} Mbps")

if __name__ == "__main__":
    main()
