# 三平台巡检与维护

## 运行

在仓库根目录使用 Python 3.11+、Node.js 22+ 和独立虚拟环境，执行以下命令。

```powershell
python -m pip install -r native_host/requirements.txt
python native_host/host.py --check-platforms
```

Windows 构建的 Host 也支持同一参数，无需启动 Chrome。可直接在解压目录中运行。

```powershell
.\native_host\yt_autodownload_host.exe --check-platforms
```

默认分支包含 [Platform health 工作流](../.github/workflows/platform-health.yml) 后，每周一 13:17 UTC 在 Windows 上运行，可在 Actions 手动触发。工作流仅需仓库读取权限，先跑离线测试，再输出巡检摘要和保留 30 天的 JSON 报告。任何一项异常都会使这次巡检失败。Windows 打包流程单独检查 EXE，公网结果仅供参考。两者均不会因巡检结果自动发布版本。

## 如何阅读结果

[固定公开样本](../native_host/platform_health.py)逐个执行，每项最长 60 秒。脚本不会读取浏览器 Cookie、安装目录中的旧登录状态或下载队列，也不请求音视频文件。报告仅包含 UTC 时间、运行时版本、检查项、状态、原因码和数量。手动使用 `--probe-url` 会显示更详细的标题或错误，分享前需检查敏感信息。

| 样本 | 成功条件 | 不涵盖 |
| --- | --- | --- |
| YouTube 视频、B 站单视频 | 同时检测到音轨和视频轨，排除缩略图与已标记 DRM 的格式 | 直链可用性、完整传输、登录权益 |
| B 站收藏夹、合集 | 能读到含 ID 或链接的条目 | 列表中的每条视频都能播放 |
| 酷狗公开歌单 | 既有分页和总数校验通过，曲目非空 | 账号个人歌单、每首曲目的权益 |
| 酷狗单曲 | 取得非试听的播放信息且格式受支持 | 音频文件内容、长度和转码 |

全部通过时退出码为 0。其他情况为 1，先定位具体平台和样本。

- `limited` 表示样本遇到 HTTP 401 / 403 / 412 / 429、登录、验证或内容权限限制。除单项内容限制外，同平台剩余检查记为 `skipped`，下一轮再试。保留访问限制，不追加请求。单次 CI 出口受限不足以断定所有用户受影响。
- `failed` 表示运行环境、网络、样本或解析异常。先看 `runtime_missing`、`host_error`、`timeout`、`network`。样本失效时核对官网公开状态。若多次出现 `empty_list`、`missing_formats` 或 `extraction_failed`，核对接口结构和提取器版本。
- `ok` 只说明该样本通过表中的检查。样本标题、曲目和数量会变化，不能把历史总数当作固定阈值。

## 更新前验证

1. 比较相邻两次报告，区分出口限制、单个资源下架和可复现的解析缺陷。保留旧样本的离线测试，替换已失效的公开样本时记录原因。
2. 对照 [yt-dlp 发布记录](https://github.com/yt-dlp/yt-dlp/releases)核对受影响的平台。在独立分支固定候选版本，并检查 EJS、Node、httpx 与打包结果。B 站合集适配仅作用于当前下载器实例，升级后需复核可选昵称请求是否仍会影响有效列表。
3. 在虚拟环境执行以下回归。两项本地传输只使用程序生成的测试音。涉及运行时行为变更时，同步更新扩展清单和 Host 版本。

```powershell
python -m pip check
python -m unittest discover -s tests
foreach ($test in Get-ChildItem tools/test_*.js, tests/test_*.js) { node $test.FullName }
python native_host/host.py --smoke-local-mp3
python native_host/host.py --smoke-local-kugou
```

4. 检查 Windows 构建的握手、安装升级、两条本地转码链路和公网检查结果。仅将通过验证的改动提交审阅。
