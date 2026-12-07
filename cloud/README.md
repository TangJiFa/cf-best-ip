# 云函数自动更新排名

每天定时在**国内云**上跑一次扫描：生成候选 → TLS 握手筛选 → 测速 → 取前 N 名 → 通过 GitHub API 覆盖仓库里的 `best.txt`。

- 入口：腾讯云 `function.main_handler` / 阿里云 `function.handler`
- 依赖：仅 Python 标准库
- 实测耗时：约 45 秒（185 候选）

## 1. 创建 GitHub 令牌

GitHub → 头像 → Settings → Developer settings → Personal access tokens →
**Fine-grained tokens** → Generate new token：

| 项 | 值 |
|---|---|
| Repository access | Only select repositories → `TangJiFa/cf-best-ip` |
| Permissions → Contents | **Read and write** |
| Expiration | 90 天（到期后重建） |

生成后复制 `github_pat_...`，**只填到云控制台的环境变量里，不要发给任何人**。

## 2. 腾讯云 SCF（推荐）

1. 打开 <https://console.cloud.tencent.com/scf/list> → 新建
2. 选「从头开始」，函数名 `cf-best-ip`，地域选**广州**或**上海**
3. 运行环境：**Python 3.9**；提交方法：**本地上传 zip**（用 `scf.zip`）
4. 执行方法：`function.main_handler`
5. 高级设置：
   - 内存 128 MB
   - 超时时间 **120 秒**
   - 环境变量：
     - `GITHUB_TOKEN` = 上一步的令牌
     - `WORKER_HOST` = `aa.17972933.xyz`
     - （可选）`TOP_N` = `10`
6. 触发器 → 创建触发器 → **定时触发器**
   - Cron：`0 0 8 * * * *`（秒 分 时 日 月 周 年，即每天 08:00）
   - 时区：UTC+8
7. 点「测试」跑一次，返回 JSON 里应有 `"pushed": true`

## 3. 阿里云 FC

1. 打开 <https://fcnext.console.aliyun.com/> → 创建函数 → 空白函数
2. 运行环境 **Python 3.10**，上传 `scf.zip`
3. 请求处理程序：`function.handler`
4. 内存 128 MB、超时 **120 秒**
5. 环境变量同上
6. 触发器 → 定时触发器 → Cron `0 0 8 * * *`，时区 `Asia/Shanghai`

## 4. 注意事项

- **云函数出网是多线 BGP，不等于你的移动卡**。它比美国 runner 准得多，但不是完全等价；
  想完全对齐，可在**移动云**开一台最低配按量 ECS 跑同一份代码（把 `function.py` 当脚本跑即可）。
- 每次约跑 185 个候选、下载约 25 MB 出网流量，免费额度完全够。
- 若日志显示 `push_error` 为 GitHub 超时，把触发时间错开到凌晨，或改用国内 Git 托管。
- `DRY_RUN=1` 可只测速不推送。
