# Changelog

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [v3.5.0] - 2026-12-04

### 新增

- 浏览器指纹画像 API 与会话级指纹隔离。
- 活跃操作租约、会话容量与清理策略增强。

### 修复

- Cookie 按 domain/path/expiry 同步，避免旧值覆盖。
- 并发创建/关闭会话的锁与引用回收。
- HTTP 客户端统一使用 curl_cffi，并同步 CookieStore。

## [v3.4.15] - 2026-11-15

### 修复

- Cookie 按 domain/path/expiry 管理，浏览器同步会删除失效 Cookie，避免重复值和旧值覆盖。
- 活跃操作租约阻止 TTL/容量清理误删；创建失败时回滚实例引用。
- HTTP 请求继承 session 代理，Cookie 头按名称去重。

### 改进

- 收紧挑战判定，普通 403/429 不再触发过盾；execute 500 记录具体堆栈。

## [v3.4.14] - 2026-11-06

### 修复
- 画像环境变化时浏览器实例关闭流程重入池锁导致死锁；改用可重入锁。
- 标签页读取超时后清理失效句柄，避免后续请求复用死标签页。
- 挑战状态以真实页面标记为准，并撤销失效的并行资格。

## [v3.4.13] - 2026-11-01

### 修复
- 同域队列导航遇到 HTTP 500 时短退避重试一次，避免瞬时站点错误丢弃 URL。

## [v3.4.12] - 2026-11-01

### 修复
- 过盾成功后同域并发限制为 2，避免队列请求突发把站点打成 HTTP 500。
- 队列导航失败增加退避重试，后续 URL 不再直接丢弃。

## [v3.4.11] - 2026-11-01

### 修复
- 过盾成功后释放同域等待队列并并发执行；探针超时但页面已正常时同样放行。

## [v3.4.10] - 2026-11-01

### 修复
- Managed Challenge 自动点击 Turnstile；同域单探针串行过盾，成功后并行。
- 保护新 `cf_clearance` 不被旧 Cookie 覆盖；临时 `auto_*` 标签页统一关闭。

## [v3.4.7] - 2026-10-31

### 修复

- Cloudflare 挑战求解增加硬截止，避免超时后继续重试导致请求长时间挂起。
- 导航 Cookie 合并 Session CookieStore，避免 `cf_clearance` 被显式 Cookie 覆盖。

## [v3.4.6] - 2026-10-31

### 修复

- **同一 Session 下不同标签页无法并行**：Session 锁改为只保护 `_tabs` 注册表和 active 指针，导航、读取、点击、输入、截图、下载、m3u8 探测改用独立 tab 锁。同一 tab 仍串行，不同 tab 可并行，Cookie 仍由 Session 共享。
- **过盾并发风暴**：没有 `cf_clearance` 时按 `session + domain` 串行导航，避免并发请求各自创建“请稍候”标签页；已有有效 clearance 后同域 tab 恢复并行。
- **失效 clearance 被反复复用**：挑战失败后将 domain 标记为需要重新过盾，并通过 CDP 删除失效的 `cf_clearance` / `cf_chl_*`；后续请求重新串行过盾。
- **导航中途切页**：显式 `tab_name` 不再被同 URL 的活动页截胡；读取复用页面时复核实际 URL，避免返回其他请求中途导航后的内容。
- **标签页生命周期**：临时 tab 在 `finally` 关闭；失败导航只清理本次创建的 tab，不销毁旧页；用户标签页不由持久会话关闭。
- **标签页关闭失败**：`close_tab` 成功后才移除句柄，失败保留以便重试；`create_tab` 失败增加 CDP 兜底。
- **代理切换泄漏**：`set_proxy` 真正关闭旧标签页后再销毁旧上下文，不再只从字典移除。
- **SessionManager 并发**：会话注册表、持久化文件和 LRU 删除加锁，避免并发创建/删除/保存互相破坏。
- **API 阻塞事件循环**：`list_sessions`、`get_cookies`、`delete_cookie` 改为线程执行；`ExecuteRequest` 支持指定 `tab_name`；`NavigateRequest.local_storage` 正确转发。
- **browser_fetch 临时页**：GET 使用独立临时 tab，结束后关闭，避免污染活动页。
- **内嵌 Turnstile 空等**：无 Turnstile 线索的普通页面立即跳过组件检测，减少导航固定等待。

### 测试

- 补充同 Session 不同 tab 并行、同域 clearance 后并行、失败 tab 清理、显式 tab 不被截胡、关闭失败保留句柄、原子快照读取和异步客户端契约测试。

## [v3.4.5] - 2026-10-19

### 修复

- **新版 Turnstile 复选框无法定位**：部分站点（观众、我堡）Turnstile 复选框位于 closed shadow root，`input[type=checkbox]` 等选择器全部未命中，导致一直等待验证超时。现补充 `label` / `.cb-lb` / `aria-checked` 等选择器，并在完全找不到元素时按 iframe 左上角 `(30, 32)` 坐标点击兜底；点击后继续用 success/token 判定。
- **DrissionPage 依赖升级**：最低版本提升到 `5.0.0b1`，同步 `uv.lock`。

## [v3.4.4] - 2026-10-08

### 修复

- **实例达上限时跨画像复用致指纹错配**：`ensure_browser_with_profile` 在实例数达 `MAX_BROWSERS` 时可能把请求 A 画像的会话跑在 B 画像实例上，导致 UA/指纹与 session 声明不一致被 Cloudflare 拦截。现达上限优先回收空闲实例（含 default）腾位、不跨画像复用，无空闲则临时新建；`ensure_browser_with_profile` 返回实际实例 key 保证引用计数正确，`MAX_BROWSERS` 默认 5 → 2（`src/core/browser_manager/pool.py`）
- **会话级 `user_agent` 与指纹画像身份冲突致 Cloudflare 过盾失败**：补丁 Chromium 的 `navigator.userAgentData.*`（brands/platform/platformVersion）与 WebGL 渲染栈由画像 env 决定，CDP 只能改 `navigator.userAgent` / 旧版 `navigator.platform`。当会话声明的 UA 平台/主版本与绑定画像（或默认画像）不一致时，会出现「UA 说 Windows、`userAgentData.platform` 说 Linux、WebGL 泄漏 Mesa」的自相矛盾，Cloudflare Turnstile 直接拒绝、一直卡在 5 秒盾。现创建会话时校验 UA 与画像的「平台 + Chrome 主版本」：
  - 一致 → 原样使用；
  - 冲突且存在匹配画像 → 自动绑定匹配画像（`navigator.userAgentData`/WebGL 与 UA 自洽）；
  - 冲突且无匹配画像 → 忽略 UA 覆盖、保留画像原生 UA，并记录 warning。
  （`src/fp/ua.py` 新增 `ua_identity` / `profile_fits_ua`，`src/services/session_service.py` 新增 `_reconcile_ua_profile` / `_choose_profile_for_ua`）
- **会话级 UA 覆盖清空 UA-CH metadata**：`_apply_user_agent` 原调 `tab.set.user_agent()` 仅发送 `Emulation.setUserAgentOverride` 的 `userAgent/platform`，会清空 `_apply_ua_metadata` 写入的 `userAgentMetadata`，导致 `navigator.userAgentData.brands=[]`、`platform=''`。现改为携带完整 metadata 的 `Emulation` 覆盖（`src/core/session/base.py` 新增 `_build_ua_override` 统一复用）。
- **会话创建响应暴露实际生效的身份**：`Session.to_dict()` 新增 `user_agent`（生效值，None 表示覆盖被放弃）、`ua_override_applied`、`requested_user_agent`、`requested_fp_profile_id`、`profile_reconciled`，供调用方感知 UA 被放弃或画像被自动切换（不再静默改变身份）。

## [v3.4.3] - 2026-09-10

### 修复

- **会话级 UA 覆盖未同步 `navigator.platform`**：`CreateSessionRequest.user_agent` 过去只改 UA 字符串与 brand/fullVersion，`navigator.platform` 仍由实例启动的指纹 env 决定，形成「UA 说 Mac、platform 说 Linux」的自相矛盾；Cloudflare Turnstile 会因此拒绝渲染组件，页面出现空 token 的 `.cf-turnstile` 容器（表现为一直过不了盾）。现按 UA 派生平台，`_apply_user_agent` 统一用 `Emulation.setUserAgentOverride` 覆盖 UA + platform，`_resolve_ua_values` 的 `uad_platform` 同步跟随会话 UA（`src/fp/ua.py`、`src/core/session/base.py`）
- **browser_fetch 非 GET 标签页缺少网络层 UA-CH 覆盖**：`_create_fetch_tab` 未调用 `_apply_ua_metadata`，与 `_create_tab_internal`/`create_tab` 不一致，HTTP 头与 JS 指纹可能矛盾；现已对齐（`src/core/session/fetch.py`）

## [v3.4.2] - 2026-09-10

### 修复

- **五秒盾误判致正常页面被判为挑战**：`FIVE_SECOND_SELECTORS` 的 `span[class*="second"]` 子串匹配命中 NexusPHP 种子页的 `torrent-type-badge--secondary`（audiences.me 单页 100 处），页面被误判为五秒盾，等满超时返回 `solved:false`，并因“已判定为挑战”跳过内嵌 Turnstile 分支。现改为整词匹配 `[class~="second"]` / `[class~="countdown"]`
- **无内嵌 Turnstile 时白等整个挑战超时**：`solve_embedded_widget` 原在剩余预算 >4s 期间持续轮询等待组件出现，普通页面每次导航被拖满 timeout（`example.com` 实测 39.6s）。现组件出现等待最多 3s，页面无组件立即返回（实测 39.6s → 11.2s）

## [v3.4.1] - 2026-09-09

### 修复

- **内嵌 Turnstile 竞态导致“变勾后报错/反复验证”**：低配设备上判定慢一拍可能造成“成功后再次点击”或把残留旧 token 误判为通过，引发 token 重复/过期提交。现改为：只认点击后新生成的 token、检测 expired/error 态、成功后立即锁定禁止重试、expired 连续出现即停止（不再无限重试）

## [v3.4.0] - 2026-09-06

### 新增

- **支持任意 UA**：指纹画像/会话可声明任意版本 UA（含远低于/高于当前基线的版本），`brand`/`fullVersion` 由 UA 的 `Chrome/<major>` 自动派生（`src/fp/ua.py`），JS `userAgentData` 与网络层 UA-CH（brands/fullVersionList）自动自洽，不再回退二进制版本造成不一致
- **冒烟脚本 `scripts/smoke_chrome.py`**：独立 compose project（不触碰生产容器）一键跑 mac/windows 身份在 deviceandbrowserinfo 的 `isBot=false` 与 javlib Cloudflare 过盾矩阵，输出 JSON/退出码，支持 `--down` 清场
- **升级脚本 `scripts/set-chrome-version.sh`**：以 `.chrome-version` 为 Chrome 版本单一事实源，一键同步 Dockerfile ARG / compose / 文档引用
- **Chrome 版本双通道一致性测试**：`.chrome-version` 文件与镜像内 `ENV CHROME_VERSION` 两条读取通道一致性（`tests/test_chrome_version.py`）

### 变更

- **patched Chrome 升级 153.0.7991.0 → 155.0.8044.0**：Dockerfile/`.dockerignore`/compose/`.chrome-version`/UA 兜底全引用对齐；镜像默认取 155；x64/arm64 发布资产（含 `build-manifest.txt` 溯源）见 `linyuan0213/nexus-chrome-bin`

### 重构

- **fp_patches 迁出为独立工程 chromefp**：Chrome 指纹补丁/构建/发布链路不再内嵌本仓库，本仓库仅消费 `chrome-<版本>` 二进制（GitHub release + SHA256 校验）

## [v3.3.4] - 2026-09-03

### 修复

- **网络层 UA-CH 请求头与 JS `userAgentData` 对齐**：`Network.setUserAgentOverride` 的 `platformVersion`/`architecture`/`model` 改为逐字段取自画像 env（`FP_UAD_PLATFORM_VERSION`/`FP_UAD_ARCH`/`FP_UAD_MODEL`），不再硬编码空串/`x86_64`——修复声称 Windows/macOS 时 `Sec-CH-UA-Platform-Version` 请求头为空或缺失、与页面 JS 高熵值矛盾、被 Cloudflare 判为异常的问题（实测 javlibrary / ourbits 的 Cloudflare 挑战通过）
- **`Accept-Language` 与 `navigator.languages` 对齐**：`--lang`/`--accept-lang` 改为按实例 `FP_LANGS` 生成，不再全实例固定 `zh-CN`
- **默认实例架构自洽**：`base_fp_env` 的 `FP_UAD_ARCH` 由 `x86` 修正为 `x86_64`，与默认 Linux x64 UA 一致
- **内嵌 Turnstile 求解严格限时**：点击后等待 token 的窗口放宽至 15s（实测 token 多在点击后约 7s 到达）；主循环剩余预算不足时不再发起新的 iframe 定位/点击，避免组件无响应时求解拖过 deadline 导致请求长时间挂起
- **失败导航清理孤儿标签页**：`navigate` 挑战处理/读取异常时关闭本次新建标签页，避免失败重试循环在实例里累积 `about:blank` 孤儿页
- **nginx 代理超时兜底**：FastAPI `location /` 增加 `proxy_read_timeout 1800s`，慢挑战不再被 nginx 默认 60s 上游超时截断成 504

## [v3.3.3] - 2026-09-02

### 修复

- **会话释放后保留空闲实例**：引用归零后不立即关闭 Chrome 实例，由空闲 TTL 回收，避免频繁会话操作反复重启浏览器

## [v3.3.2] - 2026-08-30

### 修复

- **API Key 复制按钮在非安全上下文（http://IP）失效**：`navigator.clipboard` 仅安全上下文可用，`execCommand` 兜底改为离屏 textarea + `setSelectionRange` + 选区恢复，兼容局域网 IP 访问
- **nginx /ui/ 缓存策略**：`index.html` 不缓存、带哈希的 assets 长缓存 immutable，避免发布后浏览器加载旧版前端（截图缩放/下载等新功能不生效）

## [v3.3.1] - 2026-08-30

### 修复

- **构建失败**：`chrome-cache/` 被 .gitignore 整体忽略，CI/新克隆构建时 `COPY chrome-cache/` 计算 cache key 报 `"/chrome-cache": not found`。改为忽略目录内容、保留 `.gitkeep` 占位，本地包不存在时自动回退 GitHub Releases 下载

## [v3.3.0] - 2026-08-30

### 新增

- **Nexus Chrome Manager 管理前端**（`/ui/`）：Vue 3 + Vite 的可视化管理台，包含概览、会话（导航过盾、截图缩放/下载、标签页、Cookie 管理、点击/拖拽/输入/JS 交互、noVNC 实时画面）、指纹画像（CRUD、版本历史、回滚、灰度发布）、实例监控、事件中心、请求调试台、API Keys 管理、设置页
- **统一认证体系**（设置 `AUTH_PASSWORD` 启用）：登录页签发 24h 短期 session token；第三方程序用 API Key（`ncmk_` 前缀、SHA-256 存储、scope 路径级限权、可吊销）；全局中间件保护 API 与 WebSocket；未设置时保持本地模式不鉴权。新增端点：`POST /api/auth/login|logout`、`GET /api/auth/config|me`、`GET/POST/DELETE /api/auth/keys`
- **实例手动拉起**：`POST /instances/{key}/restart` 主动拉起已停止实例（沿用创建时指纹环境）
- **Cookie 删除**：`DELETE /sessions/{id}/cookies?domain=&name=`（镜像存储级）
- **遗留会话清理**：`DELETE /sessions/recovered` 清空遗留记录
- **平台字体配置**：画像字体/电池/时区环境自洽（`fp/render.py` + `platform_fonts.py`）
- **ruff 内部导入规则**：`TID`（禁相对导入）+ `PLC0415`（禁函数级导入），测试目录豁免

### 修复

- **CF 盒子挑战永不点击**：含 `challenges.cloudflare.com` 脚本的拦截页被误判为托管挑战而干等。改为有可定位 Turnstile 组件（shadow root + iframe 就位）时优先点击复选框
- **复选框坐标偏移**：iframe 内元素 rect 是 iframe 相对坐标，CDP 点击需叠加 iframe 在主页面视口的绝对偏移
- **人性化点击**：复选框点击改贝塞尔轨迹（移动 + 按下/释放）+ ±3px 抖动，最多重试 3 次
- **过盾耗时**：`page.html` 全量读取 6 次 → 1 次（标题快路径）；`tag:iframe` 定位（跨域约 10s）→ `css:iframe`（0.01s）；一次挑战只连接一次跨域帧
- **Xvfb 残留 socket 误判**：容器重启后 `/tmp/.X11-unix/Xn` 残留 + slim 镜像无 pgrep 导致 Xvfb 不启动、Chrome 报 Missing X server。改用 unix socket 连接探测判断存活性
- **websockify 泄漏**：部分死亡重启 / 实例对象替换时旧进程未清理，同端口多进程共享导致 noVNC 能看不能点。VncStack 按端口注册表 + 部分死亡先整体停止
- **截图免导航**：无活跃标签页时自动创建 about:blank 标签页，不再报"没有活跃的标签页"
- **导航自动携带 Cookie**：未显式传 cookie 时自动携带会话内已存储的同域名 Cookie
- **遗留会话注册表膨胀**：记录带 `updated_at`，超 7 天自动过期裁剪
- **nginx**：`/ui/` 静态资源 SPA 回退 + `mime.types`（修复 JS MIME text/plain）

### 变更

- `/status` 移除 VNC 敏感字段（迁至认证后的 `GET /api/auth/me`）
- 遗留会话提示条新增"清除遗留记录"按钮

## [v3.2.6] - 2026-08-29

### 修复

- **内嵌 Turnstile 复选框定位兼容新版结构**：新版 Turnstile 的 shadow host 是 `cf-turnstile-response` 输入框的兄弟 div（`wrapper > [div(host), input]`），旧逻辑取输入框父级 shadow root 返回 None，导致签到页复选框找不到、从不点击、Turnstile 一直卡在"人机验证"。现在回退到兄弟 div 的 shadow root，`locate_turnstile_box` 能正确定位并点击复选框

## [v3.2.5] - 2026-08-12

### 修复

- **`CF_WIDGET_FIX_JS` 清空（根治 WebGL 参数覆盖失效）**：旧版 JS monkey-patch 在 `getParameter` 层硬编码 `MAX_VERTEX_ATTRIBS=256`、viewport=32768 等，拦截所有 C++ 层覆盖。清空后 attribs=16、viewport=16384 正常生效
- **指纹配置经命令行开关传递**：Chrome 会剥离渲染/GPU 子进程的环境变量，`FP_*` 无法经 `getenv` 到达 WebGL caps 补丁。改为 `--fp-env-*` 小写开关传递（Chrome 保留开关给所有子进程）
- **vulkan 渲染模式**：headful X11 下 Chrome 默认选的 legacy `--use-angle=swiftshader-webgl` 可被 Google reCAPTCHA 检测（库不初始化）。显式 `--use-angle=vulkan`（SwANGLE）后 reCAPTCHA v3 评分 0.9（human）
- **Managed Challenge 优先于 Turnstile 盒挑战**：托管拦截页误判为盒挑战导致误点超时
- **CI pyright 修复**：pydantic 模型 `__init__` 误报统一处理，pre-commit 与 CI 检查范围对齐

### 新功能

- **画像 WebGL 参数自动生成**：画像未设 `webgl_params` 时按目标平台（macOS/Metal、Windows/D3D11、Linux/Mesa）自动生成自洽能力值，无需手动配置

### 指纹检测（CloakBrowser 基准）

- reCAPTCHA v3：**0.9（human）**
- Cloudflare Turnstile / FingerprintJS / BrowserScan：**全部 PASS**
- incolumitas：1 fail（WEBDRIVER spec，W3C 规范测试）
- TLS 指纹：cipher 哈希与真实 Chrome 一致

## [v3.2.4] - 2026-08-08

### 架构重构

- **拆分 `core/session.py`（1031 行）为 `session/` 包**：按职责沿继承链拆分 `base / cookies / fetch / download / media / tabs / session / manager / events`，全部文件 <300 行，消除 Session 上帝类
- **拆分 `core/browser_manager.py`（736 行）为 `browser_manager/` 包**：`env / process / instance / pool / vnc`，导入路径保持兼容
- **`/request` 编排逻辑下沉至 `services/request_service.py`**：挑战判定、响应头清洗、fetch→浏览器网络栈/navigate 回退策略链，`routes.py` 431→324 行
- **拆分 VNC 生命周期**：x11vnc + websockify 进程栈提取为 `vnc.py`（`VncStack`）

### 新功能

- **指纹配置中心**：`/api/profiles` 画像 CRUD、灰度、回滚、HMAC 签名下发、节点心跳
- **WebGL 深度伪装**：画像参数/视口/扩展过滤（`webgl_params`、`webgl_viewport_dims`、`webgl_extensions_remove`）+ 多厂商 persona 预设（Intel/NVIDIA/AMD/Apple）
- **默认指纹环境补桌面典型网络参数**：`FP_NET_RTT=50`、`FP_NET_DOWNLINK=10`

### 修复

- **Docker 构建修复**：sha256 校验文件名不匹配导致构建失败；依赖层/系统层缓存优化；`--no-dev` 镜像瘦身；`TARGETARCH` 默认值移除
- **画像缓存失效**：创建/更新/回滚/灰度后 `invalidate_cache`，避免 TTL 内新会话拿到旧 env
- **httpx 迁移至 httpx2**（starlette TestClient 弃用 httpx）
- **清理过时的 SwiftShader/JS 注入补丁链路**（运行时已切换为 C++ 编译期 patch）
- 移除 noVNC resize 默认值改写与 `--cap-add=SYS_NICE`（新版二进制已关闭 DCHECK，不再需要）

### 其他

- README 同步重构后的架构、完整端点清单与配置说明
- 质量治理：pyright strict 0 错误、ruff 0 错误、159 测试通过

