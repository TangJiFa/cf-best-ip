# cf-best-ip

自用 Cloudflare 优选 IP 列表，按本机（中国移动）实时测速生成。

- `best.txt` — 面板/客户端直接可用的优选列表，格式 `IP:443#节点名-速度`
- `scan.py` — 扫描脚本：测 TLS 握手 + 2MB 下载，自动排序输出

## 用法

```bash
python3 scan.py --host <你的 Worker 域名> --speed 12 --out best.txt
```

## 订阅地址

```
https://cdn.jsdelivr.net/gh/<用户名>/<仓库名>@main/best.txt
```

> 数据为某一时点的实测结果，Anycast 路由会随时间变化，建议定期重扫。
