# 发布与更新

客户端请求 origin 推导出的 GitHub 仓库 `/releases/latest`，仅使用正式 Release 附件中的 `update.json`。比较依据为 versionCode；versionName 只展示。同名版本的高构建号显示“修复构建”。关于页保留 commit 并显示构建号。

启动或 Activity 进入前台时检查，按请求发起时间保存 24 小时间隔（失败也计入；手动请求也计入自动间隔）。手动检查立即执行，可加入进行中的请求，不受间隔和跳过限制。跳过仅记录一个 versionCode。网络请求使用单一进程级后台执行器、连接/读取超时、HTTPS 和有限重定向，Activity 离开前台会关闭弹窗。没有后台服务、任务或推送。自动失败不打扰用户；手动失败可重试。依赖 GitHub 可达性，无镜像、服务器或 APK 内 Token。下载按钮打开 Release 页面，用户自行下载并确认安装。

## 本地准备

普通 `./gradlew :app:assembleDebug` 不递增版本。准备发布时运行：

```sh
python3 scripts/release.py prepare
```

需要 Python 3、curl、已认证的 GitHub CLI、Android SDK build-tools、现有 debug 签名密钥和网络。脚本从 origin 解析仓库，分页检查全部历史 Release（包括草稿/预发布的已有 APK），下载历史 APK 并提取 versionCode、包名、minSdk 和证书；有 update.json 时同时核对哈希和版本，无元数据时直接读取历史 APK，无法确定就停止。会将当前 code 提升到历史最高值以上；已准备但未发布的更高 code 可复用，versionName 可保持原值。

脚本构建 assembleDebug，使用 aapt/apksigner 从实际 APK 提取并校验信息，将 `pin-top-<versionName>-build-<versionCode>.apk`、`update.json`、准备状态和发布说明写入被忽略的 `build/release/`。元数据包含 versionCode、versionName、minSdk、apkName、sha256、完整 commit，并额外记录包名与签名证书。update.json 不维护在源码中。

当前分发使用 **debug 签名**，不能随意重新生成 `~/.android/debug.keystore`。脚本与历史包比对证书，签名不同即停止。换密钥会使老用户无法覆盖安装。

## 提交授权与发布

沿用既有授权：发布前 fetch，检查工作区与远端分支。如果准备过程改变了版本或有其他未提交修改，先概述状态，询问是否提交并推送；只有缺推送则只询问推送。未得到授权不执行这些动作。用户明确仅本地打包时在本地准备后结束。只有用户明确授权后才执行提交、推送和发布。

版本变更提交并推送后，再运行 prepare，以便 APK 内 commit 和元数据对应干净且已同步的构建提交。之后执行：

```sh
python3 scripts/release.py publish --notes-file CHANGELOG.md
```

publish 再次校验工作区、完整 HEAD、远端包含此提交、实际 APK、历史构建号和签名。首次 versionName 使用原约定的同名 Tag（例如 `0.1.0`），先创建草稿 Release，再上传并验证后转正式、设为 latest。同版本修复使用原 Release；**保留原 Tag，不移动或强推**。原 Tag 指向首次发布代码，实际修复包提交写入 update.json 和 Release 正文。Release 不可变或为预发布时停止；正文保留原说明并追加构建号、commit、SHA-256 和签名说明，可使用 --notes-file 指定用户可读的发布说明；未指定时保留线上正文并追加构建记录。草稿附件通过已认证的 GitHub CLI API 下载验证。

顺序固定为：上传新 APK → 替换 update.json → 下载线上元数据及 APK 核对版本、哈希、签名 → 更新正文并设 latest 正式版 → 删除旧 APK。中途失败保留旧 APK；客户端在元数据替换窗口可能提示附件未就绪，稍后重试即可。禁止绕过脚本并行发布；脚本通过本地文件锁及 GitHub 临时分支 `pintop-release-lock` 的原子创建拒绝并发发布，正常退出后删除锁分支。进程被强制终止可能留下锁；必须确认没有发布正在运行后，才可手动删除该锁分支并重试，脚本不会自动抢占。

失败后直接重新运行 publish，复用 build/release 中相同构建，不重复递增。同名附件只有字节完全一致才复用，绝不覆盖不同 APK。若另一发布已使用更高构建号则停止，重新准备新构建。不要删除准备状态后手工复用已发布 code。

## 验证

```sh
./gradlew :app:assembleDebug :app:lintDebug :app:testDebugUnitTest
python3 -m unittest discover -s scripts -p 'test_*.py'
```

测试覆盖构建号比较、24 小时间隔边界、跳过/手动覆盖、新构建提醒、元数据与 APK 缺失/未就绪/哈希冲突、系统版本不兼容、HTTP 错误、断网、超时和 HTTPS 重定向；发布测试验证构建号分配、上传和验证后清理顺序、冲突构建拒绝、签名/元数据/哈希校验。真实线上写入与失败恢复需在获得发布授权后验证。

设备验收：用历史同签名 APK 安装并保留权限/数据，覆盖安装新包，确认权限和数据保留；在有正式 update.json 的线上 Release 后，测试关于页手动检查、同 versionName 更高 code 的修复提示、跳过及前后台限流。旧版没有更新检查能力，用户必须先手动安装一次包含该功能的新包。

GitHub API 参考：[Releases](https://docs.github.com/en/rest/releases/releases)、[Release assets](https://docs.github.com/en/rest/releases/assets)。

## 首轮本地验证（2026-12-14，发布授权之前）

assembleDebug、lintDebug、testDebugUnitTest 均通过，7 个 Java 测试和 4 个发布脚本测试通过；Lint 仅有既有 targetSdk 35 的 OldTargetApi 警告。读取真实历史 0.1.0 APK 确认最高 code 为 1，本地 APK 的包名、minSdk、版本、SHA-256 可提取并验证，证书与历史包一致。普通编译仍为 0.1.0 / code 1，未执行发布准备增号。

没有连接设备/模拟器，未验证覆盖安装保留数据和真实设备交互；线上 Release 尚无 update.json，未完成真实线上成功更新检查。本次未提交、推送或发布，附件上传/替换与失败恢复使用模拟 API 测试，尚未实际写入 GitHub。
