# AGENTS.md — `babylink-releases`

- 本仓库仅承载 **BabyLink（敏宝成长与微前端护理系统）** 公开 GitHub Actions 持续集成门禁与自动化校验工作流，不存放任何私有业务源码、签名密钥或证书。
- **所有云端构建均在本公开仓库执行**：通过 `source-target.json` 锁定私有源码仓 `CodeEagle/BabyLink` 的精确 40 位小写 commit SHA，利用只读 Deploy Key (`BABYLINK_SOURCE_KEY`) 在 Runner 临时目录 `babylink-source` 拉取源码并运行全部测试与 `fastlane check_all` 门禁。
- **私有源码擦除红线**：所有针对私有源码仓 `CodeEagle/BabyLink` 的检出步骤必须显式声明 `persist-credentials: false`，且检出目录 `babylink-source` 必须在每个 Job 末尾通过 `if: always()` 强制删除（`rm -rf -- babylink-source`）。
