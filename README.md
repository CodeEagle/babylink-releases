# BabyLink Cloud CI & Verification (`babylink-releases`)

BabyLink（敏宝成长与微前端护理系统）公开云端持续集成与质量门禁仓库。所有源码保存在私有仓库 `CodeEagle/BabyLink`，公开仓库仅保存 CI 工作流并通过 `source-target.json` 锁定私有提交 SHA 执行构建与校验。

## 云端自动化门禁

1. **`js-and-ble-bumble` (`ubuntu-24.04`)**：
   - PocketJS 单元、TCA、i18n、Mesh 与 BLE 协议测试 (`bun run --cwd js test`)；
   - Node.js 安全、EXIF 抹除与边界套件 (`bun run --cwd js test:edge`)；
   - 跨栈 BLE 5.0 协议、3 节点混沌重连、离线抓包解析与 Google Bumble LocalLink 严格闭环 (`test:ble:bumble:strict`、`test:ble:chaos:strict`、`ble_bumble_peer_harness.py --mode local-loopback`)；
   - 零 Demo 生产态 QuickJS 字节码编译 (`BABYLINK_STRIP_DEVTOOLS=1`) 与演示数据清除校验 (`assets/app.qjbc`)。
2. **`fastlane-check-all` (`macos-15`)**：
   - 全平台发布环境自检（iOS / Android / macOS 签名与工具链配置 + Google Bumble LocalLink 严格闭环：`bundle exec --gemfile=fastlane/Gemfile fastlane check_all`），并将最新状态摘要写入 `ci-status` 分支的 `latest.json`。

## 使用说明

首次建仓、配置只读 Deploy Key (`BABYLINK_SOURCE_KEY`) 并触发首轮云端门禁：

```bash
bash /Users/lincoln/Develop/GitHub/AppStore/babylink-releases/scripts/bootstrap-github-repos.sh
```

后续推送私有源码并触发公开仓库 CI：

```bash
bash /Users/lincoln/Develop/GitHub/AppStore/babylink-releases/scripts/push-source-and-trigger-ci.sh "更新说明"
```
