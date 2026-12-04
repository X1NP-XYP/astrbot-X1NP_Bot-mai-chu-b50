# 编译 mai-arcade-server.exe

本插件的机台扫码取分功能依赖 <https://github.com/xzadudu179/mai-arcade>（MIT）。
出于隐私与合规考虑，本仓库与 Release **不附带**预编译的 `mai-arcade-server.exe`。请按以下步骤自行下载源码、填入自己的 KeyChipID / AimeChipID 并本地编译。

## 1. 准备 Go

任选一种：

- 安装 Go 1.22+ <https://go.dev/dl/>；
- 或者下载便携版：

  ```powershell
  # 以 1.27.3 为例
  Invoke-WebRequest https://go.dev/dl/go1.27.3.windows-amd64.zip -OutFile go.zip
  Expand-Archive go.zip -DestinationPath .\go
  ```

## 2. 下载源码

```powershell
# 直接访问 GitHub 较慢时可以用 gh-proxy
Invoke-WebRequest https://gh-proxy.com/https://github.com/xzadudu179/mai-arcade/archive/refs/heads/master.zip -OutFile mai-arcade.zip
Expand-Archive mai-arcade.zip -DestinationPath .\mai-arcade
```

## 3. 编译前补丁

> **时区补丁（建议）**：若运行环境不在 UTC+8，上游按本机本地时区解析 SGID 的 12 位时间戳并向 AimeDB 发送本地时间戳时，刚获取的二维码可能被误判为过期。编译前可调整两处：
>
> - `internal/protocol/sgid.go`：`time.ParseInLocation(..., time.Local)` → 改用 `time.FixedZone("CST", 8*60*60)`；
> - `internal/protocol/aime.go`：`timestamp := c.now().Format(...)` → 改用 `timestamp := c.now().In(sgidLocation).Format(...)`。
>
> **AimeDB 请求与 KeyChipID 配置**：
>
> - `internal/protocol/api.go`：`aimeRequest` 增加 `TitleKey string \`json:"titlekey"\``，常量 `AimeTitleKey = "SDGB"`；请求体为 `{"chipID","openGameID","key","qrCode","timestamp","titlekey"}`（缺 `titlekey` 时 AimeDB 可能返回 `errorID=54`）；
> - `AimeChipID` 请填入**你自己的 KeyChipID**（格式参考 `AXXX-XXXXXXXXXXX`）；同时 **`DefaultClientID` 必须与 chipID 同源**（去掉横线后的前 11 位，格式参考 `AXXXXXXXXXX`，否则 `UserLoginApi` 可能返回 `102`）；
> - `internal/protocol/title.go` 的 `Login` 里可注释掉登录前的 `primeSession`（Preview 会消耗 AimeDB 的一次性 token，导致紧接着的 `UserLoginApi` 返回 `102`）。
>
> **OAuth Bearer 补丁（若启用水鱼 OAuth 上传）**：
>
> - `internal/sync/divingfish.go`：新增 `divingFishAuthHeaders(credential)`，当 `credential` 以 `Bearer ` 开头时发送 `Authorization: Bearer ...`，否则仍发 `Import-Token`；`loadRemote` 与 `upload` 均使用它。
>
> **机台资料 / PC 补丁（若要在 MAGiCAL 分表中展示头像/姓名框/游玩次数）**：
>
> - `internal/service/probe.go` 的 `Verify` 可在同一次 `s.session` 里先 `client.Music` 再 `client.Profile`，返回 `Profile` 与 `PlayCounts`（键 `musicId-levelIndex`）；Profile 读取失败不阻断成绩，放入 warnings 即可。

```powershell
cd .\mai-arcade\mai-arcade-master
$env:GOCACHE = "$PWD\..\gocache"
$env:GOPATH  = "$PWD\..\gopath"
$env:TMP     = "$PWD\..\tmp"
$env:TEMP    = "$PWD\..\tmp"
go build -trimpath -ldflags "-s -w" -o ..\mai-arcade-server.exe .\cmd\mai-arcade-server
```

## 4. 放入插件目录并验证

```powershell
Copy-Item .\..\mai-arcade-server.exe "<AstrBot目录>\data\plugins\astrbot_plugin_maimai_b50\bin\mai-arcade-server.exe" -Force
& "<AstrBot目录>\data\plugins\astrbot_plugin_maimai_b50\bin\mai-arcade-server.exe" --help
```

也可以将编译好的二进制放到任意位置，并在插件配置项 `arcade_bin` 中填入其路径。重启 AstrBot 后，插件会在下次 `/更新` 或 `/b50 <二维码>` 时自动拉起该程序。

## 协议版本

上游默认协议版本为 `1.55`；游戏更新后如果持续读不到成绩，可在上游仓库确认新版本，并将插件配置的 `arcade_protocol_version` 改为新版本（或重新编译上游默认值）。
