# 第三方组件与素材说明

本插件自身代码以 MIT 许可证提供。下面列出实现过程中参考/使用到的第三方内容。

## 1. 版式与分区规则

- [Moemu/Nonebot-Plugin-Rikka](https://github.com/Moemu/Nonebot-Plugin-Rikka)（MIT）
  - 参考了舞萌「Best 35 + Best 15」、中二「Best 30 + Selection 10 + New 20」的分区方式与成绩图信息排布。
  - 本插件**没有**拷贝其 `painters/` 源码，也没有使用它依赖的 `static/` 游戏 UI 资源包（姓名框、评级图标、框架图、字体等）。
- [Yuri-YuzuChaN/maimaiDX](https://github.com/Yuri-YuzuChaN/maimaiDX)
  - Rikka 渲染逻辑的上游项目，本插件仅参考其 B50 分区思路。
- [Shio796/maimai-b50-image-generator](https://github.com/Shio796/maimai-b50-image-generator)（MIT）
  - 参考了其「定数 → Rating」「按像素宽度截断曲名」等处理方式；未直接拷贝代码。

## 2. 机台扫码取分

- [xzadudu179/mai-arcade](https://github.com/xzadudu179/mai-arcade)（MIT）
  - 通过玩家二维码（SGWCMAID）从舞萌 DX 机台读取完整成绩并同步到查分器的工具，提供 CLI 与本地服务两种形态，实现了机台协议、`GetUserMusicApi` 完整成绩接口，并能够获取 FC / FS 标识。
  - 出于隐私与合规考虑，本仓库与 Release **不附带**预编译二进制文件；使用者需自行从上游仓库编译 `mai-arcade-server` 并填入自己的 KeyChipID / AimeChipID（格式参考 `AXXX-XXXXXXXXXXX`），本插件将其作为本机子进程调用。
  - 二维码（SGWCMAID）只通过本机 POST 请求体传递；服务令牌随机生成、只放环境变量；不修改上游许可证要求。
  - 协议来自社区逆向实现，会随游戏更新失效；使用风险（账号限制、出口 IP 封禁）由使用者自行承担。
  - 许可证全文：`bin/LICENSE-mai-arcade.txt`。

## 3. Rating 计算规则
- 舞萌 DX：`Rating = 定数 × 达成率系数`，按达成率区间取值并截断为整数。
- 中二节奏：`Rating = 定数 + 分数加成`，按分数区间取值，截断到两位小数；玩家 Rating 为 Best30 + New20 共 50 首的平均值。

这些是游戏公开的计算规则，插件内的 `b50/rating.py` 为独立实现，用 `fractions.Fraction` 保证截断结果与游戏一致。

## 4. 图片与数据接口

| 内容 | 来源 | 说明 |
| --- | --- | --- |
| 舞萌 DX 成绩 | `https://www.diving-fish.com/api/maimaidxprober/query/player` | 水鱼查分器公开查询接口 |
| 中二节奏成绩 | `https://maimai.lxns.net/api/v0/chunithm/player/...` | 落雪查分器开发者接口，需开发者密钥 |
| 中二曲库 | `https://maimai.lxns.net/api/v0/chunithm/song/list` | 公共接口，用于补曲名/定数 |
| 曲绘 / 名牌 / 角色立绘 | `https://assets2.lxns.net`、`https://www.diving-fish.com/covers` | 按需下载到本地缓存，不随插件分发 |

游戏画面、曲绘、角色、名牌等素材版权归 SEGA / 各权利方所有。本插件仅在用户主动查询时临时下载这些素材用于生成自己的成绩图，不打包、不再分发。

## 5. 字体

插件默认使用操作系统自带字体（Windows 下依次尝试 `msyhbd.ttc`、`msyh.ttc`、`Dengb.ttf`、`simhei.ttf`、`simsun.ttc`；数字依次尝试 `bahnschrift.ttf`、`seguisb.ttf` 等），不随插件分发字体文件。也可以用 `font_main` / `font_num` 指定自己的字体。

## 6. MAGiCAL B50 分表生成器

- `b50/magical/` 为舞萌 MAGiCAL 风格 B50 分表生成器，由 **Claude Opus 5.5** 开发，随本插件以 **MIT** 许可证一并开源。
- 插件通过 `b50/render/magical.py` 将 `MaiPlayer` 数据适配到该渲染器，并复用插件的曲绘缓存与字体配置。

## 7. 机台资料与 B50 素材

- 头像 / 姓名框 / 背景框：按机台扫码返回的 `iconId` / `nameplateId` / `frameId`，
  从落雪公开素材站 `https://assets2.lxns.net/maimai/{icon,plate,frame}/<id>.png`
  按需下载并缓存。
- 称号文字：机台返回 `trophyId`；`b50/magical/maimai_titles.json` 为称号 ID 与称号名称/稀有度（`name` / `rareType`）映射表，用于将 ID 转换为称号文字。
- 分表左上角标识：本插件**不附带**任何商业游戏 LOGO 图片，默认由程序生成文字描述（`BEST 50` + 版本名），用户可在配置项中通过 `magical_logo_image` 或 `magical_logo_text` 自行替换。
- 这些资料只用于本地出图，不写入水鱼。
