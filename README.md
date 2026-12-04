# astrbot_plugin_maimai_b50

给 AstrBot 用的**舞萌 DX / 中二节奏 Best 50 查分图**插件。

> **开发署名与重要依赖说明**
> - **Vibe Coding 声明**：本插件代码全部为 Vibe Coding 完成，可能存在未经人工审查的 Bug，请自行评估并在使用前注意备份数据。
> - **开发署名**：本插件由 **DeepSeek 4.1 Flash** 初步构筑，由 **Gemini 4 Neon** 完善；舞萌 B50 分表生成器（`b50/magical/`）由 **Claude Opus 5.5** 开发。
> - **二维码传分依赖**：本插件的获取二维码传分功能依赖另一个开源项目 **[xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade)**（MIT）：通过玩家二维码（SGWCMAID）从舞萌 DX 机台读取完整成绩并同步到查分器的工具，提供 CLI 与本地服务两种形态，实现了机台协议、`GetUserMusicApi` 完整成绩接口，并能够拿到 FC / FS 标识。
> - **编译与 KeyChipID 说明**：出于隐私与合规考虑，本仓库与 Release **不附带**预编译的 `mai-arcade-server.exe`。如需使用机台扫码传分功能，请使用者自行从上文 [xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade) 项目拉取源码、填入自己的 KeyChipID / AimeChipID（格式参考 `AXXX-XXXXXXXXXXX`），并参照 [tools/REBUILD-mai-arcade.md](tools/REBUILD-mai-arcade.md) 本地编译后放入 `bin/` 目录（或在配置项 `arcade_bin` 中指定路径）。

- 舞萌 DX：走 [水鱼查分器](https://www.diving-fish.com/maimaidx/prober/) 的 `query/player` 接口，生成 **Best 35 + Best 15**。
- 中二节奏：走 [落雪查分器](https://maimai.lxns.net/) 的 `chunithm/player/...` 接口，生成 **Best 30 + Selection 10 + New 20**。
- 舞萌分表使用 `b50/magical/` 的 **MAGiCAL** 渲染器（深紫→洋红→金色魔法主题，默认版本文字 **PRISM PLUS/2026**；**不附带**任何商业游戏 LOGO 图片，左上角默认绘制生成器文字描述，可在配置中替换为自定义图片或文字，也可切换默认页脚标识或自定义页脚标识）；中二使用内置 PIL 渲染器。
- 扫码取分时，机台资料里的头像、姓名框、称号和每首曲目的 PC 会按 QQ 保存到本地，**只用于 B50 出图，不写入水鱼**；没有扫码资料的账号会退回默认样式。
- 曲绘/名牌/角色立绘按需从查分器公开资源接口下载并缓存；帮助图已打包至插件内的 `docs/maimai-b50-guide.png`（也可在配置中自定义路径）。

![舞萌 DX Best 50](docs/preview_maimai.jpg)

![中二节奏 Best 50](docs/preview_chunithm.jpg)

> 预览图是用 `tools/render_preview.py` 的内置假数据生成的，真实查询会显示你自己的成绩。

## 一、指令

| 指令 | 说明 |
| --- | --- |
| `/maib50 [水鱼用户名\|QQ号]` | 舞萌 DX Best 50 |
| `/chub50 [好友码\|QQ号]` | 中二节奏 Best 50 |
| `查查b` / `查b` / `查b50` / `wmb50` / `舞萌b50` / `b50` | 等同 `/maib50`（纯文本，**不需要**加 `/` 或 @ 机器人） |
| `查查z` / `查z` / `zeb50` / `中二b50` / `chu50` | 等同 `/chub50`（纯文本） |
| `/更新 <SGWCMAID>`（也可纯文本「更新 <二维码>」） | 扫码取分 → 更新水鱼 → 绑定机台账号；**不出图** |
| `/b50 <SGWCMAID>`（或 `查查b <二维码>`） | 扫码取分 → 更新水鱼 → 生成新的 B50 分表 |
| `/解绑ID` | 解除 QQ 与舞萌机台账号的绑定 |
| `/登出` | 查看机台会话/自动登出状态与 10 分钟上传保护 |
| `/绑定水鱼` | **私聊**完成一次水鱼账号 OAuth 设备授权（推荐，之后不用 token） |
| `/解绑水鱼` | 解除水鱼 OAuth 授权 |
| `/绑定水鱼token <Import-Token>` | **私聊**发送，绑定水鱼 Import-Token（OAuth 不可用时的兜底） |
| `/解绑水鱼token` | 删除自己的水鱼 Import-Token |
| `/b50绑定 水鱼 <用户名>` | 绑定自己的水鱼账号，之后 `/maib50` 不用带参数 |
| `/b50绑定 中二 <好友码>` | 绑定自己的中二好友码，之后 `/chub50` 不用带参数 |
| `/b50解绑 [水鱼\|中二\|全部]` | 解绑 |
| `/b50状态` | 查看密钥、机台服务、曲绘缓存、图片数量 |
| `/b50锐评 [开\|关]` | 开关 B50 成绩锐评（有变化评变化，没变化随机抽 5 首） |
| `/b50帮助` | 指令帮助（发送内置 `docs/maimai-b50-guide.png`，缺图时回退文本） |
| `/x1np` | 管理员自动取码传分：校验 `x1np_owner_qq` 与防重传冷却 → 请求本地桥接服务 `POST /qr` 获取 `SGWCMAID` → 调用 `mai-arcade` 同步水鱼并生成 B50（描述可在配置中自定义） |
| `/x1nptest` | 管理员自动取码测试：校验 `x1np_owner_qq` → 请求本地桥接服务 `POST /qr` → 回显打码后的 `SGWCMAID`，不更新成绩（描述可在配置中自定义） |

说明：

- 不带参数时，优先用**已绑定的账号**；没有绑定就用**发指令的 QQ 号**去查（需要该 QQ 在对应查分器里绑定过）。
- 也可以 @ 一个群友来查他的成绩（`@某人 查查b`），此时以被 @ 的 QQ 号为准。
- 中二节奏的「好友码」是 15 位数字；只写 10 位以内的数字会被当成 QQ 号。
- 群聊里纯文本指令也能唤起机器人；如果不想让它这么积极，把 `enable_plain_trigger` 关掉即可。
- `/绑定水鱼token` 只接受私聊，群里发会提示「请私聊机器人」——它是账号密钥，不能让别人看到。

## 二、安装

1. 把整个 `astrbot_plugin_maimai_b50` 目录放到：

   ```
   AstrBot\data\plugins\astrbot_plugin_maimai_b50\
   ```

2. 依赖（AstrBot 自带的 venv 里通常已有）：

   ```powershell
   AstrBot\.venv\Scripts\python.exe -m pip install -r AstrBot\data\plugins\astrbot_plugin_maimai_b50\requirements.txt
   ```

3. （如需机台扫码取分）从 [xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade) 编译 `mai-arcade-server.exe`（参见 [tools/REBUILD-mai-arcade.md](tools/REBUILD-mai-arcade.md)），放入 `AstrBot\data\plugins\astrbot_plugin_maimai_b50\bin\`，或在配置项 `arcade_bin` 中指定路径。

4. 重启 AstrBot。日志里出现下面这行就说明加载成功：

   ```
   [astrbot_plugin_maimai_b50] 已加载：字体 xxx，落雪开发者密钥 已配置/未配置 ...
   ```

5. 在 AstrBot 控制台 →「插件」→「舞萌/中二 Best50」→ 配置里填写 `lxns_developer_token`（见下一节）。

## 三、落雪密钥

中二节奏的数据必须带落雪密钥才能查，两种密钥任选其一。同时配置时优先用开发者接口（能查任何人），个人密钥作为没有开发者密钥时的备选。

### 3.1 开发者密钥（推荐，能查任何人）

1. 用要申请密钥的账号登录 <https://maimai.lxns.net/>，完成邮箱验证。
2. 打开 <https://maimai.lxns.net/developer>，申请成为开发者，拿到开发者密钥（例如 `<你的落雪开发者密钥>`）。
3. 填到插件配置的 `lxns_developer_token`。
4. 被查询的玩家需要在 <https://maimai.lxns.net/user/settings> 打开
   「允许第三方读取谱面成绩」，否则接口会返回 403。

### 3.2 个人 API 密钥（没申请到开发者密钥时的过渡方案）

个人密钥只能查**密钥主人自己**，但申请简单：

1. 登录 <https://maimai.lxns.net/user/profile>，生成个人 API 密钥（请求头 `X-User-Token`）。
2. 填到插件配置的 `lxns_user_token`。
3. 使用方式二选一：
   - 发一次 `/b50绑定 中二 <你的好友码>`，之后 `/chub50` 直接查自己；
   - 或者直接把好友码写在指令后面：`/chub50 123456789012345`；
   - 也可以把 `lxns_user_token_qq` 填成自己的 QQ，之后用这个 QQ 发 `/chub50` 就行。
4. 别人的 QQ / 好友码不会用到你的个人密钥（会提示缺少开发者密钥），不会串号。

> 个人接口返回的玩家信息没有 `name_plate` 字段，因此分表右上角用称号代替名牌显示。

### 3.3 两个密钥的区别

| | 开发者密钥 | 个人 API 密钥 |
| --- | --- | --- |
| 配置项 | `lxns_developer_token` | `lxns_user_token` |
| 请求头 | `Authorization` | `X-User-Token` |
| 能查谁 | 任何开放授权的玩家 | 只能查密钥主人自己 |
| 适用 | 群 bot / 多用户 | 只查自己时先用 |

舞萌用的是水鱼公开查询接口，**不需要**密钥；但如果用 QQ 号查询，该 QQ 必须已在水鱼绑定账号并同意用户协议，否则会提示「该用户尚未同意用户协议」。

## 四、配置项

配置保存在 `AstrBot\data\config\astrbot_plugin_maimai_b50_config.json`，也可以在控制台的插件配置页修改。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `x1np_owner_qq` | 空 | 允许调用 `/x1np`、`/x1nptest` 的管理员 QQ 号（留空则禁用该功能） |
| `x1np_cmd_desc` | 内置说明 | `/x1np` 指令的自定义功能描述（用于帮助文本展示） |
| `x1np_test_cmd_desc` | 内置说明 | `/x1nptest` 指令的自定义功能描述（用于帮助文本展示） |
| `x1np_refusal_text` | 内置拒绝提示 | 非管理员 QQ 调用 `/x1np` 或 `/x1nptest` 时的拒绝回复文案 |
| `x1np_done_text` | `自动获取二维码并更新 B50 分表完成！` | 自动取码更新 B50 完成后的提示文案 |
| `x1np_bridge_url` | `http://127.0.0.1:6197` | 本地二维码桥接服务地址（接收 `POST <url>/qr`） |
| `x1np_bridge_token` | 空 | 二维码桥接服务 Bearer 令牌（留空则读取令牌文件） |
| `x1np_bridge_token_file` | 空 | 二维码桥接服务令牌文件路径（留空用插件数据目录下的 `x1np_bridge_token`） |
| `x1np_timeout_seconds` | `180` | 等待二维码桥接服务返回 SGWCMAID 的超时时间（秒） |
| `lxns_developer_token` | 空 | 落雪开发者密钥，可查任何开放授权的玩家 |
| `lxns_user_token` | 空 | 落雪个人 API 密钥，只能查密钥主人自己 |
| `lxns_user_token_qq` | 空 | 个人密钥对应的 QQ，填了之后该 QQ 发 `/chub50` 直接走个人接口 |
| `divingfish_import_token` | 空 | 全局兜底 Import-Token（OAuth 不可用时才用） |
| `divingfish_client_id` | 空 | 水鱼 OAuth 应用 `client_id`（OAuth 上传主逻辑） |
| `divingfish_client_secret` | 空 | 水鱼 OAuth 应用 `client_secret`（OAuth 上传主逻辑） |
| `divingfish_auth_base` | `https://auth.diving-fish.com` | 水鱼 OAuth 服务地址 |
| `arcade_enabled` | `true` | 启用机台扫码取分 |
| `arcade_allowed_qqs` | 空 | 允许使用扫码更新的 QQ；留空=所有人（各自绑定凭证），非空=仅这些 QQ |
| `arcade_cooldown_seconds` | `180` | 同一 QQ 两次扫码更新的短冷却 |
| `arcade_update_cooldown_seconds` | `600` | 成功更新后同一用户同一账号的上传保护（10 分钟） |
| `arcade_protocol_version` | `1.55` | 机台协议版本 |
| `arcade_timeout_seconds` | `240` | 单次扫码操作超时 |
| `arcade_rate_burst` | `30` | 机台服务限频窗口内的请求数 |
| `arcade_bin` | 空 | 自定义 `mai-arcade-server` 路径（留空用插件 `bin/` 目录） |
| `arcade_log_level` | `info` | 机台服务日志级别 |
| `cooldown_seconds` | `15` | 同一会话查分冷却，0 为不限制 |
| `data_cache_seconds` | `60` | 查分结果缓存时间 |
| `request_timeout` | `15` | 请求查分器超时（秒） |
| `enable_plain_trigger` | `true` | 允许「查查b / wmb50 / zeb50」这类纯文本指令 |
| `fetch_assets` | `true` | 下载曲绘、名牌、角色立绘；关掉后全用占位图 |
| `show_song_id` | `false` | 在成绩卡片上显示曲目 ID |
| `background_image` | 空 | 自定义背景图路径，留空用 MAGiCAL 魔法渐变 |
| `magical_title` | 空 | MAGiCAL 分表称号，留空用默认称号 |
| `magical_title_rarity` | `normal` | MAGiCAL 称号稀有度：`normal`/`bronze`/`silver`/`gold`/`rainbow` |
| `magical_version_name` | `PRISM PLUS/2026` | MAGiCAL 分表版本名 |
| `magical_logo_image` | 空 | 自定义 B50 分表左上角 LOGO 图片路径（留空则使用生成器默认文字描述；本插件不附带商业 LOGO 图片） |
| `magical_logo_text` | 空 | 自定义 B50 分表左上角 LOGO 替代文字（未使用 LOGO 图片时生效，留空默认显示 `BEST 50`） |
| `magical_use_custom_footer` | `false` | 启用自定义 B50 分表页脚标识（关闭时保留默认 `Generated By X1NP Bot` 标识，开启时使用下方 `magical_footer_text`） |
| `magical_footer_text` | `Generated By AstrBot B50` | 自定义 B50 分表页脚标识文字（开启 `magical_use_custom_footer` 后生效） |
| `help_image_path` | 空 | 自定义帮助图片路径（留空则使用插件内置的 `docs/maimai-b50-guide.png`） |
| `font_main` | 空 | 中文字体路径，留空自动找微软雅黑/黑体 |
| `font_num` | 空 | 数字字体路径，留空自动找 Bahnschrift/Segoe UI |
| `keep_render_files` | `20` | 保留最近多少张生成的分表 |
| `divingfish_api_base` | `https://www.diving-fish.com/api/maimaidxprober` | 水鱼接口 |
| `lxns_api_base` | `https://maimai.lxns.net/api/v0` | 落雪接口 |
| `lxns_assets_base` | `https://assets2.lxns.net` | 落雪游戏资源 CDN |
| `divingfish_covers_base` | `https://www.diving-fish.com/covers` | 水鱼曲绘 |

## 五、它是怎么工作的

```
/maib50 ──► 水鱼 POST query/player {username|qq, b50:true}
              └─ charts.sd / charts.dx ──► MaiPlayer ──┐
                                                        ├─► 渲染 1600×1702 PNG ──► QQ
/maib50 ──► 曲绘：assets2.lxns.net/maimai/jacket/{id}.png
              失败时退回 diving-fish.com/covers/{id:05d}.png

/chub50 ──► 落雪 GET chunithm/player/qq/{qq}（或 /player/{好友码}）
            └─ GET chunithm/player/{好友码}/bests ──► Best30 + Selection10 + New20
               GET chunithm/song/list（公共接口，补曲名/定数）
               GET 曲绘 / 名牌 / 角色立绘 ──► 渲染 1600×2038 PNG ──► QQ
```

几个细节：

- 中二节奏的 Rating 由 `Best30 + New20` 共 50 首取平均（Selection 10 只是候补，不计入），插件里的单谱 Rating 与总分都按游戏公式截断到两位小数。
- 水鱼接口在部分版本里字段名是 `songs_id`，插件对 `song_id` / `songs_id`、`title` / `song_name` 都做了兼容。
- 查分结果默认缓存 60 秒；曲绘下载后会一直复用，同一首歌不会反复请求。
- 生成图片保存在 `AstrBot\data\plugin_data\astrbot_plugin_maimai_b50\render`，只保留最近 `keep_render_files` 张。
- 曲绘/名牌缓存在 `...\plugin_data\astrbot_plugin_maimai_b50\cache`，可以随时删除，下次会自动重新下载。

## 六、扫码更新成绩（SGWCMAID）

舞萌 1.53+ 的账号唯一凭证是玩家二维码（`SGWCMAID` + 12 位时间戳 + 64 位十六进制，共 84 字符），
从「舞萌|中二」服务号 → 玩家二维码获取，有效期约 10 分钟。

插件通过 [xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade)（MIT）读取机台完整成绩
（含 FC/FS），合并水鱼现状后上传，再用更新后的水鱼数据生成 B50：

```
/更新 <SGWCMAID> ──► 校验二维码 → 绑定检查 → 机台取分 → 写入水鱼 → 绑定机台账号（不出图）
/b50 <SGWCMAID>  ──► 同上 → 重新查询水鱼 → 渲染 B50 → 发送（消息里带「本次 B50 分表更新时间」）
/解绑ID          ──► 解除 QQ 与机台账号的绑定
```

> 使用前请先按 [tools/REBUILD-mai-arcade.md](tools/REBUILD-mai-arcade.md) 自行编译 `mai-arcade-server.exe`（填入你自己的 KeyChipID / AimeChipID）并放到 `bin/` 目录或配置 `arcade_bin`。

### 6.1 账号凭证（OAuth 为主，Import-Token 兜底）

扫码更新会把成绩写进 **OAuth 授权的水鱼账号**。推荐每个用户私聊机器人发送：

```
/绑定水鱼
```

按提示打开 `https://auth.diving-fish.com/device?user_code=...` 完成一次水鱼账号授权。
插件只保存返回的 `sub` / 用户名，不保存用户的 access token；之后每次上传前用
`on-behalf-of` 换一个 5 分钟 Bearer 令牌，调 `GET /player/records` 和
`POST /player/update_records`。删除授权：`/解绑水鱼`。

旧的 Import-Token 仍保留为兜底：

```
/绑定水鱼token <Import-Token>
```

只有用户没有完成 OAuth 授权、或 OAuth 换票失败时才会用它。Import-Token 保存在
`AstrBot\data\plugin_data\astrbot_plugin_maimai_b50\bindings.json`，不要把该文件发给别人。

全局配置里的 `divingfish_import_token` 只是最后的兜底，而且**只会**给
`arcade_allowed_qqs` 里列出的 QQ 使用（或给已配置的管理员自动取码指令使用）；`arcade_allowed_qqs` 留空时，普通扫码指令不会使用全局 token。

### 6.2 绑定规则

- 第一次成功使用会把机台 `userId` 绑定到你的 QQ。
- 之后如果二维码指向别的账号，插件会回复
  「请使用与本人QQ账号绑定的账号，如需解绑请输入/解绑ID」，并且**不会**写入水鱼。
- `/解绑ID` 解除后可以绑定新的账号。

### 6.3 水鱼 OAuth（现在上传主逻辑）

水鱼已经给应用开通 `prober.records.write`。现在扫码更新**默认走 OAuth**：

1. 用户私聊机器人发送 `/绑定水鱼`；
2. 插件调用 `/oauth/device_authorization`，把 `https://auth.diving-fish.com/device?user_code=...`
   和用户码发给用户，用户在浏览器里确认一次；
3. 插件轮询拿到设备 token，从 JWT 里取 `sub`，并读取水鱼用户名，保存到该 QQ 的绑定里；
4. 之后每次 `/更新`、`/b50 <二维码>`、`/x1np` 上传前，用
   `grant_type=urn:diving-fish:params:oauth:grant-type:on-behalf-of` +
   `subject=sub:<id>` 换一个 5 分钟有效的 access token，
   以 `Authorization: Bearer` 调 `GET /player/records` 和 `POST /player/update_records`。

因此**用户不再需要提供 Import-Token**，只需要授权一次；`/解绑水鱼` 解除授权。

旧的每用户 Import-Token 仍保留为兜底（OAuth 未绑定或换票失败时使用），但不再是主路径。
`mai-arcade` 的 sync 支持 `Bearer ...` 形式的 credential，上传时自动改用 `Authorization` 头。

### 6.4 管理员自动取码传分（`/x1np` 与 `/x1nptest`）

`/x1np` 与 `/x1nptest` 是一组**受管理员 QQ 限制的本地二维码桥接调用指令**，不再绑定任何固定个人账号，可在插件设置中自由指定归属管理员 QQ 与命令描述。

**运行逻辑**：

1. **权限与冷却校验**：
   - 未填写 `x1np_owner_qq` 时，回复提示先配置管理员 QQ，不发起桥接请求；
   - 发送者 QQ 不等于 `x1np_owner_qq` 时，回复可自定义的 `x1np_refusal_text`；
   - `/x1np` 在发起取码前还会检查 10 分钟防重传冷却（`arcade_update_cooldown_seconds`）。
2. **请求本地桥接服务**：
   - 插件读取 `x1np_bridge_token`（或 `x1np_bridge_token_file` 指向的令牌文件），带上 `Authorization: Bearer <token>` 请求 `POST <x1np_bridge_url>/qr`（请求体 `{"source": "astrbot"}`）；
   - 桥接服务需返回 JSON：`{"ok": true, "sgid": "SGWCMAID..."}`（失败返回 `{"ok": false, "error": "..."}`）。
3. **校验与后续执行**：
   - 插件使用 `normalize_sgid` 校验 84 位 `SGWCMAID` 格式，日志中仅保留前缀与 12 位时间戳，其余自动打码（`mask_sgid`）；
   - `/x1nptest`：直接回显打码后的二维码，不访问机台或查分器；
   - `/x1np`：复用与 `/b50 <SGWCMAID>` 相同的更新链路（机台取分 → 写入水鱼 → 重新查分 → 渲染 B50），并在完成时附上可自定义的 `x1np_done_text` 与更新时间。

**相关可配置项**：

- `x1np_owner_qq`：指定允许调用的管理员 QQ 号；
- `x1np_cmd_desc` / `x1np_test_cmd_desc`：自定义 `/x1np`、`/x1nptest` 在文本帮助中的描述；
- `x1np_refusal_text` / `x1np_done_text`：自定义无权限拒绝文案与更新完成文案；
- `x1np_bridge_url` / `x1np_bridge_token` / `x1np_bridge_token_file` / `x1np_timeout_seconds`：配置本地桥接服务地址、鉴权令牌与超时时间。

### 6.5 自动登出与 10 分钟上传保护

- `mai-arcade` 的每次 `verify` / `sync` 在登录后都会在 `defer` 里调用 `UserLogoutApi`，
  正常结束、异常和超时路径都会尝试登出；登出失败会作为 warning 返回。
  所以插件**不会保持机台会话**，`/登出` 是查看状态/确认自动登出，而不是必须执行的步骤。
- 成功更新水鱼后，同一 QQ + 同一机台账号在 **10 分钟**内再次发起
  `/更新`、`/b50 <二维码>` 或 `/x1np` 会被拒绝，并提示：
  `请勿重复上传成绩，10分钟后再试`
- 这段时间只暂停**新的二维码更新**，`/maib50`、`/chub50` 等普通查询仍然可用。
  10 分钟后自动恢复；可用 `/登出` 查看剩余时间。
- 配置项：`arcade_update_cooldown_seconds`（默认 600，设为 0 关闭）。

### 6.6 B50 成绩锐评

- 用 `/b50锐评` 开关（也可 `/b50锐评 开|关`），默认关闭，按 QQ 保存。
- 开启后，普通查询 `/b50`、`查查b`、`/maib50` 会直接从当前 B50 随机抽 5 首写锐评；
  扫码更新 `/b50 <二维码>`、`/x1np` 则在同步成绩前读取一次水鱼旧成绩，同步后再读一次，
  比较 `(song_id, level_index)` 的成绩变化；有变化时用变化条目，并把锐评追加在分表文字后面。
- 锐评使用**当前会话的人格**（AstrBot persona）作为 system prompt，并额外加入舞萌/中二
  术语说明：评级 D~SSS+（SSS+ 常叫「鸟加/鸟+」）、难度 1~15、
  Basic/Advanced/Expert/Master/Re:Master、DX 分、FC/AP/FS 等，避免模型说不懂音游。
- 有变化时只发送变化成绩（最多 12 条）；**没有变化时从当前 B50 里随机抽 5 首**
  作为锐评素材，并在提示词里说明“本次没有分数变化”，避免模型编造涨分。
- Provider 不可用、调用失败或 B50 为空时只发正常 B50，不影响上传和出图。

### 6.7 注意
- 二维码 10 分钟有效、一次性；失败后请重新从公众号获取。
- 机台建议同一账号 5 分钟不超过 3 次，插件默认 3 分钟冷却（`arcade_cooldown_seconds`）。
- 每天凌晨 4:00–7:00 游戏维护，读不到账号信息。
- 机台协议会随游戏更新失效，届时需要按 [tools/REBUILD-mai-arcade.md](tools/REBUILD-mai-arcade.md) 重新编译/更新 `mai-arcade-server.exe`。
- 同一账号并发登录会互相挤掉，不要同时开其他扫码工具。
- **风险**：账号可能被限制、出口 IP 可能被封（最长 48–72 小时），请自行评估后再用。
- 机台服务日志：`plugin_data\astrbot_plugin_maimai_b50\logs\mai-arcade.log`（不含二维码与 token 全文）。
- QQ/OneBot 适配器短暂断线时，插件发送消息只会记录 warning，不会再抛 `ApiNotAvailable` 把整个命令打断；适配器重连后重新执行命令即可。

## 七、目录结构

```
astrbot_plugin_maimai_b50\
├─ main.py                  AstrBot 入口：指令、纯文本触发、绑定、冷却
├─ metadata.yaml
├─ _conf_schema.json        控制台配置 schema
├─ requirements.txt
├─ README.md
├─ THIRD_PARTY_NOTICES.md
├─ b50\
│  ├─ models.py             统一数据模型
│  ├─ rating.py             舞萌/中二单谱 Rating 公式
│  ├─ divingfish.py         水鱼查分器客户端
│  ├─ lxns.py               落雪查分器客户端 + 曲库缓存
│  ├─ arcade.py             机台扫码取分（管理 mai-arcade-server 子进程）
│  ├─ assets.py             曲绘/名牌/角色立绘下载缓存
│  ├─ fonts.py              字体探测与回退
│  ├─ service.py            查询 → 缓存 → 取图 → 渲染 编排
│  ├─ magical\              MAGiCAL B50 分表生成器（Claude Opus 5.5 开发）
│  └─ render\
│     ├─ palette.py         难度色 / 评级色 / Rating 段位色
│     ├─ common.py          背景、圆角、文字截断、标签
│     ├─ magical.py         MaiPlayer → MAGiCAL 适配层
│     ├─ maimai.py          旧版舞萌 B35 + B15（渲染失败时兜底）
│     └─ chunithm.py        中二 B30 + S10 + N20
├─ bin\                     mai-arcade-server 许可与编译说明（需自行编译放入可执行文件）
├─ tools\
│  ├─ REBUILD-mai-arcade.md mai-arcade-server 编译与 KeyChipID 配置指南
│  └─ render_preview.py     用假数据渲染预览图（也可离线检查版式）
├─ tests\                   离线单元测试（含机台服务启动、消息流程）
└─ docs\                    预览图与内置帮助图（maimai-b50-guide.png）
```

## 八、自测

```powershell
cd AstrBot\data\plugins\astrbot_plugin_maimai_b50

# 离线单元测试：解析、Rating、渲染、触发词
AstrBot\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 生成两张预览图（默认会联网下载曲绘）
AstrBot\.venv\Scripts\python.exe tools\render_preview.py .\preview
# 纯离线，只看版式
AstrBot\.venv\Scripts\python.exe tools\render_preview.py .\preview --no-network
```

## 九、常见问题

| 现象 | 原因 / 处理 |
| --- | --- |
| 提示「还未配置落雪查分器密钥」 | 填 `lxns_developer_token` 或 `lxns_user_token`，见第三节 |
| 落雪 401（开发者） | 密钥错误/过期；不要填个人 API 密钥 |
| 落雪 401（个人） | 到账号详情页重新生成 `lxns_user_token`；个人密钥和开发者密钥不能混用 |
| 落雪 403 | 玩家没开「允许第三方读取谱面成绩」 |
| 落雪 404 | 好友码不对，或该 QQ 没绑定落雪 |
| 用个人密钥查别人 | 个人密钥只能查主人自己；别人的号会提示缺少开发者密钥 |
| 水鱼 400 / 「没有这个用户」 | 用户名拼写错误，或账号还没上传过成绩 |
| 水鱼 403 / 「尚未同意用户协议」 | 用 QQ 查询时该 QQ 没在水鱼绑定账号；改用 `/maib50 水鱼用户名` |
| 429 / 查询太频繁 | 两个查分器都有限流；等一会儿再查，或调大 `cooldown_seconds` |
| 提示「找不到机台服务程序」 | 本仓库不附带预编译二进制，请按 `tools/REBUILD-mai-arcade.md` 编译 `mai-arcade-server.exe` 放入 `bin/` 或配置 `arcade_bin` |
| 扫码后提示「Import-Token 无效」 | 到水鱼「编辑个人资料」重新生成，或改用 `/绑定水鱼` 进行 OAuth 授权 |
| 扫码时提示「账号还在登录状态」 | 上次会话没登出，等约 15 分钟；不要反复重试 |
| 扫码时提示「二维码已过期」 | 二维码约 10 分钟有效，请重新从公众号获取 |
| 扫码一直读不到成绩 | 可能协议版本过期（试 `arcade_protocol_version`）、KeyChipID 未正确填写、IP 被限制，或正在 4:00–7:00 维护 |
| 扫码提示「请使用与本人QQ账号绑定的账号」 | 当前二维码不是已绑定的账号；`/解绑ID` 后可换号 |
| 更新成功但 B50 查不到 | 水鱼账号没绑定：`/b50绑定 水鱼 <用户名>`，或让水鱼账号绑定你的 QQ |
| 中文显示成方块 | 系统缺中文字体；用 `font_main` 指定一个 `.ttf/.ttc/.otf` |
| 曲绘是深色占位图 | 该曲目在 CDN 上暂时没有资源，或本机访问不了 `assets2.lxns.net`；不影响其他数据 |
| 群聊里发「查查b」没反应 | 检查 `enable_plain_trigger` 是否为 true；也可能是被别的插件/风控拦下了 |

## 十、致谢与说明

- **模型开发署名**：本插件由 **DeepSeek 4.1 Flash** 初步构筑，由 **Gemini 4 Neon** 完善，舞萌 B50 分表生成器（`b50/magical/`）由 **Claude Opus 5.5** 开发。
- 分表分区规则（舞萌 35+15、中二 30+10+20）与视觉版式参考了 [Moemu/Nonebot-Plugin-Rikka](https://github.com/Moemu/Nonebot-Plugin-Rikka)（MIT）以及它上游的 [Yuri-YuzuChaN/maimaiDX](https://github.com/Yuri-YuzuChaN/maimaiDX)。
- 上游项目的分表渲染依赖一份**单独分发的游戏 UI 资源包**（姓名框、评级图标、框架图等），该资源包目前无法从公开渠道稳定获取，也不适合随插件分发；因此本插件没有直接搬运它们，而是用 PIL 自绘了卡片、表头与分区条，只从查分器公开接口取曲绘、名牌和角色立绘。
- Rating 公式参考了公开的 CHUNITHM / maimai DX 计算规则实现。
- 获取二维码传分功能依赖 **[xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade)**（MIT）：通过玩家二维码（SGWCMAID）从舞萌 DX 机台读取完整成绩并同步到查分器的工具，提供 CLI 与本地服务两种形态，实现了机台协议、`GetUserMusicApi` 完整成绩接口，并能够拿到 FC / FS 标识。许可证见 `bin/LICENSE-mai-arcade.txt`；预编译程序需由使用者自行编译并填入自己的 KeyChipID / AimeChipID。
- 游戏曲绘、名牌、角色立绘版权归 SEGA 及各权利方所有，本插件仅用于本地查询结果展示，不重新分发这些素材。
- 本插件代码以 MIT 许可证提供；详见 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`。
