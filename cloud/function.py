#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cloudflare 优选 IP —— 云函数版（腾讯云 SCF / 阿里云 FC 通用）
功能：在国内云上扫描 → 测速排名 → 通过 GitHub API 更新仓库里的 best.txt
环境变量：
  GITHUB_TOKEN   必填，GitHub PAT（对该仓库有 contents:write 权限）
  WORKER_HOST    必填，你的 Worker 域名，如 aa.17972933.xyz
  REPO           可选，默认 TangJiFa/cf-best-ip
  FILE_PATH      可选，默认 best.txt
  BRANCH         可选，默认 master
  TOP_N          可选，保留条数，默认 10
  DRY_RUN        可选，设为 1 时只打印不推送
"""
import base64, json, os, random, re, socket, ssl, sys, time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HOST = os.environ.get("WORKER_HOST", "").strip()
REPO = os.environ.get("REPO", "TangJiFa/cf-best-ip").strip()
FILE_PATH = os.environ.get("FILE_PATH", "best.txt").strip()
BRANCH = os.environ.get("BRANCH", "master").strip()
TOP_N = int(os.environ.get("TOP_N", "10"))
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

RANGES = [
    "104.16.", "104.17.", "104.18.", "104.19.", "104.20.", "104.21.",
    "104.22.", "104.23.", "104.24.", "104.25.", "104.26.", "104.27.",
    "172.64.", "172.65.", "172.66.", "172.67.", "172.68.", "172.69.",
    "172.70.", "172.71.", "162.159.", "141.101.", "188.114.",
    "103.21.244.", "103.22.200.", "103.31.4.", "190.93.240.",
    "198.41.128.", "173.245.48.", "108.162.192.", "131.0.72.",
]


DEADLINE = None          # 本次调用的硬截止时间（epoch 秒）；None 表示不限


def _left():
    """距离截止还有多少秒；没有截止时间时返回一个很大的数"""
    return 1e9 if DEADLINE is None else DEADLINE - time.time()


def gen_candidates(n_per=6):
    rnd = random.Random(int(time.time()) // 3600)   # 每小时换一批
    out = []
    for r in RANGES:
        if r.count(".") == 3:
            out += [r + str(rnd.randint(1, 254)) for _ in range(n_per)]
        else:
            out += [r + "%d.%d" % (rnd.randint(0, 255), rnd.randint(1, 254))
                    for _ in range(n_per)]
    # 去重并打乱，避免总用固定顺序
    out = list(dict.fromkeys(out))
    rnd.shuffle(out)
    return out


def _tls(ip, host, timeout=5):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["http/1.1"])
    s = socket.create_connection((ip, 443), timeout=timeout)
    return ctx.wrap_socket(s, server_hostname=host)


def probe(ip, timeout=4):
    """返回 (ip, 握手耗时, colo) 或 None"""
    if _left() <= 1:
        return None
    t0 = time.time()
    try:
        ss = _tls(ip, HOST, timeout)
        hs = time.time() - t0
        ss.sendall(("GET / HTTP/1.1\r\nHost: %s\r\nUser-Agent: %s\r\n"
                    "Accept: */*\r\nConnection: close\r\n\r\n" % (HOST, UA)).encode())
        ss.settimeout(timeout)
        d = b""
        while b"\r\n\r\n" not in d:
            c = ss.recv(1024)
            if not c:
                break
            d += c
        ss.close()
        first = d.split(b"\r\n")[0]
        if b" 200 " not in first and b" 3" not in first:
            return None
        m = re.search(rb"cf-ray: [0-9a-f]+-([A-Z]+)", d, re.I)
        return (ip, round(hs, 3), m.group(1).decode() if m else "CF")
    except Exception:
        return None


def speed(ip, mb=1.5, timeout=6):
    """通过该 IP 从 speed.cloudflare.com 下载，返回 Mbps"""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.set_alpn_protocols(["http/1.1"])
        s = socket.create_connection((ip, 443), timeout=timeout)
        ss = ctx.wrap_socket(s, server_hostname="speed.cloudflare.com")
        nbytes = int(mb * 1000 * 1000)
        ss.sendall(("GET /__down?bytes=%d HTTP/1.1\r\nHost: speed.cloudflare.com\r\n"
                    "User-Agent: Mozilla/5.0\r\nConnection: close\r\n\r\n" % nbytes).encode())
        t0 = time.time()
        total = 0
        ss.settimeout(timeout)
        while time.time() - t0 < timeout:
            c = ss.recv(65536)
            if not c:
                break
            total += len(c)
            if total >= nbytes + 200:
                break
        dt = time.time() - t0
        ss.close()
        return round(total / dt * 8 / 1e6, 2) if dt > 0 else 0.0
    except Exception:
        return 0.0


def build_list(alive, top_n):
    top = alive[: max(top_n * 2, 12)]

    def _one(r):
        # 时间不够就不再测速，直接按握手顺序补位（避免被平台强杀）
        if _left() <= 5:
            return 0.0
        return speed(r[0])

    with ThreadPoolExecutor(8) as ex:
        speeds = list(ex.map(_one, top))
    rows = [(r[0], r[2], m) for r, m in zip(top, speeds)]
    rows.sort(key=lambda x: -x[2])
    keep = [r for r in rows if r[2] >= 1.0][:top_n]
    if len(keep) < 3:
        keep = rows[:top_n]
    return [("%s:443#%s-%.1fM" % (ip, colo, m)) for ip, colo, m in keep]


def gh_request(method, url, payload=None):
    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "cf-best-ip-worker")
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=25) as r:
        return json.loads(r.read().decode() or "{}")


def push(text, summary):
    api = "https://api.github.com/repos/%s/contents/%s" % (REPO, FILE_PATH)
    cur = gh_request("GET", api + "?ref=" + BRANCH)
    payload = {
        "message": "auto: ranking update " + summary,
        "content": base64.b64encode((text + "\n").encode()).decode(),
        "branch": BRANCH,
        "sha": cur["sha"],
    }
    gh_request("PUT", api, payload)


def main(event=None, context=None):
    global DEADLINE
    if not HOST:
        return {"ok": False, "error": "缺少环境变量 WORKER_HOST"}
    if not DRY_RUN and not os.environ.get("GITHUB_TOKEN"):
        return {"ok": False, "error": "缺少环境变量 GITHUB_TOKEN"}

    t0 = time.time()
    # 预算：优先用平台给的剩余执行时间，留 25% 给测速收尾和推送
    budget = float(os.environ.get("TIMEOUT", "120"))
    try:
        if context is not None and hasattr(context, "get_remaining_time_in_millis"):
            budget = context.get_remaining_time_in_millis() / 1000.0
    except Exception:
        pass
    reserve = min(30.0, max(5.0, budget * 0.25))
    DEADLINE = t0 + max(4.0, budget - reserve)
    n_per = 6 if budget >= 60 else 4
    print("[cf-best-ip] budget=%.0fs reserve=%.0fs n_per=%d" % (budget, reserve, n_per))

    cands = gen_candidates(n_per)
    with ThreadPoolExecutor(32) as ex:
        alive = [r for r in ex.map(probe, cands) if r]
    alive.sort(key=lambda r: r[1])
    print("[cf-best-ip] scanned=%d alive=%d after %.1fs"
          % (len(cands), len(alive), time.time() - t0))
    if not alive:
        return {"ok": False, "error": "没有任何候选可达（检查 WORKER_HOST / 网络）"}

    lines = build_list(alive, TOP_N)
    text = "\n".join(lines)
    summary = time.strftime("%Y-%m-%d %H:%M") + " best=%.1fM" % max(
        [float(l.split("-")[-1].rstrip("M")) for l in lines])

    result = {"ok": True, "budget": round(budget, 1), "candidates": len(cands),
              "alive": len(alive), "kept": len(lines),
              "elapsed": round(time.time() - t0, 1), "lines": lines}

    if DRY_RUN:
        result["pushed"] = False
        return result
    try:
        push(text, summary)
        result["pushed"] = True
    except Exception as e:
        result["pushed"] = False
        result["push_error"] = "%s: %s" % (type(e).__name__, e)
        result["ok"] = False
    return result


def main_handler(event, context):
    """腾讯云 SCF 入口"""
    return main(event, context)


def handler(event, context):
    """阿里云 FC 入口"""
    return main(event, context)


if __name__ == "__main__":
    print(json.dumps(main({"manual": True}, None), ensure_ascii=False, indent=2))
