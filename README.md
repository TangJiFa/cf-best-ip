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

## 自动维护

`.github/workflows/refresh.yml` 每天 **00:20（北京时间）** 自动运行：

- 用 `validate.py` 逐个探测入口
- 连接层失败（超时/拒绝/TLS 错误）才剔除；HTTP 403 等响应视为「服务器仍在线」保留
- 有变化的自动 commit，raw / jsDelivr 地址不变

> 该流程只剔除死 IP，**不重新排名**。排名需要真实的中国网络环境，
> 请在本机运行 `./update.sh <Worker 域名>` 重新测速生成。
