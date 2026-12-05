# Readme
## 简介
这是一个 Python 小工具，用来还原被混淆的漫画图片。

众所周知，在武士道旗下的漫画连载平台 Comic Growl 上有 MyGO 和 Ave Mujica 的连载漫画，并且可以免费阅读大部分。因此，我想要将这些漫画下载收藏。但是，直接下载的漫画图片是拼图式的图片碎片（**Tile Sheet**），并不是漫画的完整页面，而是将一页内容分成了若干小块打乱后拼接在一起，这是一种常见的**反爬虫混淆技术**。

![origin](img/origin.png)

所以，这个项目就诞生了。原理很简单，先切片再重排序。
![page-01](img/page-01.png)

这是仅供我个人使用的小工具，并且 **Powered by GPT**，所以整个 项目/仓库 看上去会很“粗糙”。如果你愿意，你可以提交 PR.

## 使用方法
### 前提条件
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- 系统里已安装 Microsoft Edge（默认使用；也可以在 `config.toml` 里换成 Chrome 等）

### 运行
首次使用时，在项目根目录执行：

```bash
uv sync
```

### 下载漫画
无需手动配置远程调试端口，程序默认直接调用系统已安装的 Microsoft Edge（可在 `config.toml` 中换成 Chrome 等，见下方「配置」），并将登录态持久化到 `.edge-profile/` 和 `cookies.json`。

1. **（可选，仅需执行一次）登录**：需要抓取登录/已购/待机免费话数时，先执行：
   ```bash
   uv run main.py --login
   ```
   在弹出的 Edge 窗口中完成 Comic Growl 登录，回到终端按回车即可自动保存 Cookie。也可以在下一步选择漫画页面时直接登录。

2. **选页并下载**：直接运行（macOS/Linux 也可以执行 `./run.sh`，Windows 双击 `run.bat`）：
   ```bash
   uv run main.py
   ```
   程序会先打开浏览器，你在窗口里进入想下载的漫画页面，再回到终端按回车，程序自动接管：
   - 停在**作品目录页（系列页）**：程序列出全部话数，由你输入要抓哪些：`free`（仅免费话，默认）、`all`（全部尝试，未解锁的自动跳过），或范围如 `1-5`、`1,2,6`。整部漫画存进以作品名命名的文件夹，每话一个子文件夹；本地已存在且页数一致的话会自动跳过，想重新下载就先删掉那一话的文件夹。
   - 停在**某一话的阅读页**：直接抓这一话，并让你确认输出目录名。

### 配置
浏览器、下载重试、目录等选项在项目根目录的 `config.toml` 中配置。仓库里只带示例文件 `config.example.toml`：`config.toml` 已被 `.gitignore` 忽略，不会提交，每个用户按需复制一份再改：

```bash
cp config.example.toml config.toml
```

（Windows 用 `copy config.example.toml config.toml`。）

每一项都有内置默认值：不复制、删掉某一项或整个文件，程序都会按默认值运行：

| 配置段 | 配置项 | 默认值 | 说明 |
|---|---|---|---|
| `[browser]` | `channel` | `msedge` | Playwright 的浏览器通道，可改为 `chrome`（Google Chrome）或 `chromium`（Playwright 自带的 Chromium，需先执行 `uv run playwright install chromium`） |
| | `viewport_width` / `viewport_height` | `1280` / `900` | 浏览器窗口大小 |
| | `locale` | `zh-CN` | 浏览器语言 |
| | `launch_args` | `["--disable-blink-features=AutomationControlled"]` | 传给浏览器的额外启动参数 |
| | `sandbox` | `true` | 是否启用浏览器沙箱；在容器或 root 用户下浏览器无法启动时改为 `false` |
| | `start_url` | `https://comic-growl.com/` | 需要你手动操作浏览器时（登录、选页）首先打开的页面 |
| | `page_timeout` | `30` | 打开漫画页面时最多等待多少秒 |
| `[download]` | `retries` | `3` | 单张图片下载的最多尝试次数 |
| | `retry_delay` | `0.4` | 重试间隔（秒），逐次递增 |
| | `timeout` | `20` | 单次下载请求的超时（秒） |
| `[paths]` | `profile_dir` | `.edge-profile` | 浏览器数据目录 |
| | `cookies_file` | `cookies.json` | Cookie 快照文件 |
| | `origin_dir` | `origin` | 下载过程中的临时目录，存放原始图片和 `contentsInfo.json`，还原完成后自动清空 |

配置段或配置项写错、取值无效、TOML 语法有误时，程序会报错并指出位置。`.gitignore` 按默认名忽略 `.edge-profile/` 和 `cookies.json`，改了这两个名字后要同步修改 `.gitignore`。

## 文件结构与用途说明
- `main.py`：主入口，打开浏览器让你选好页面后抓取并还原；`--login` 用于单独登录
- `browser_fetcher.py`：Playwright 驱动浏览器（默认 Microsoft Edge）模块，负责 Cookie 持久化、系列全话展开、`contentsInfo` 捕获、原图下载与抓取前本地页数校验
- `extract_list.py`：解析 `origin/contentsInfo.json`，提取每页 4×4 拼图打乱顺序
- `rename.py`：将下载到的 `master-xxxxx-xx.jpg` 规范重命名为按序编号的 `.jpg`
- `restore_images.py`：将 4×4 打乱的拼图切片并按 `scramble` 映射重新拼接为完整 `.png`
- `config.toml`：实际读取的配置文件，由用户从示例复制得到，不提交
- `config.example.toml`：配置示例（浏览器、起始页、下载重试、目录）
- `config.py`：读取并校验 `config.toml`，缺失的项回退到内置默认值
- `pyproject.toml` / `uv.lock`：`uv` 项目配置与依赖锁文件
- `run.bat` / `run.sh`：Windows / macOS & Linux 启动脚本
