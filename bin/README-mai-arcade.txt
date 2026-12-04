mai-arcade-server.exe
=====================

来源：https://github.com/xzadudu179/mai-arcade （MIT License）

说明：
出于隐私与合规考虑，本仓库与 Release 均**不附带**预编译的 `mai-arcade-server.exe`。
如需使用扫码取分功能，请自行从上游项目 https://github.com/xzadudu179/mai-arcade 拉取源码，
参考 `tools/REBUILD-mai-arcade.md` 填入你自己的 KeyChipID / AimeChipID（格式参考 `AXXX-XXXXXXXXXXX`）
并本地编译后放入本目录（或通过插件配置项 `arcade_bin` 指定可执行文件路径）。

常用编译命令（Go 1.22+）：
    go build -trimpath -ldflags "-s -w" ./cmd/mai-arcade-server

本插件配合使用的补丁要点（详见 tools/REBUILD-mai-arcade.md）：
- SGID 的 12 位时间戳按北京时间（UTC+8）解析，AimeDB 请求 timestamp 也按 UTC+8；
- AimeDB 请求体增加 titlekey="SDGB"（缺它会返回 errorID=54）；
- AimeChipID 请填写你自己的 KeyChipID（格式参考 AXXX-XXXXXXXXXXX），
  DefaultClientID 同步改为去掉横线后的前 11 位（格式参考 AXXXXXXXXXX，否则 UserLoginApi 返回 102）；
- 注释掉 TitleClient.Login 里登录前的 primeSession（Preview 会消耗一次性 token）；
- sync 的 credential 支持 "Bearer <token>"：以 Authorization 头调用水鱼，
  其余仍按 Import-Token；用于水鱼 OAuth 上传；
- verify 在同一次机台会话里额外读取账号 Profile（头像/姓名框/称号等 ID）和
  全部成绩的 PlayCount，返回 profile / playCounts；插件仅用于本地 B50 出图，
  不会写进水鱼。

用途：通过玩家二维码（SGWCMAID）从舞萌 DX 机台读取完整成绩，并写入水鱼查分器。

本插件把该程序作为本机子进程启动，只监听 127.0.0.1 的随机端口，令牌随机生成
并只通过环境变量传递；二维码只走 POST 请求体，不写入命令行或日志。

注意：
- 机台协议会随游戏更新失效，届时需要重新编译/更新此程序；
- 使用会带来账号被限制、出口 IP 被封（最长 48–72 小时）的风险，请自行评估；
- 只操作用户自己扫码授权的账号。

许可证全文见同目录 LICENSE-mai-arcade.txt。
