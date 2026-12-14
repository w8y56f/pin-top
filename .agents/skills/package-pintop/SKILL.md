---
name: package-pintop
description: 用户要求给 PinTop 打包或发布 APK 时使用，准备可覆盖安装的 APK 和更新元数据，并发布到当前 origin 的 GitHub Release。
---

先阅读仓库根目录 `RELEASE.md`。沿用 Java/原生 Android、assembleDebug 和历史 debug 签名；不得擅自更换密钥。所有发布必须使用 `scripts/release.py`，不要手工绕过构建号、签名、哈希和附件顺序校验。

1. 普通调试不递增 versionCode。仅准备新的发布 APK 时执行 `python3 scripts/release.py prepare`。脚本核对所有历史 Release/APK，确保 code 更高；准备但未发布的 code 可复用。versionName 可不变，同名修复必须增加 code。元数据来自实际 APK，写入忽略的 build/release，不提交 update.json。
2. 发布前执行 git fetch origin，检查 git status --porcelain，核实目标远端分支包含 HEAD。若有未提交修改（包括脚本准备的版本变更）或未推送提交，先概述并询问是否提交、推送；仅缺推送只询问推送。等待授权再执行。已有明确授权不重复询问；用户仅本地打包则不发布。无法核实远端时停止发布并说明。
3. 干净且已同步后再次 prepare，使 APK 与完整构建 commit 一致。执行 `python3 scripts/release.py publish`。遵循用户已有的打包或发布授权，不增加额外确认；明确不发布的任务绝不调用 publish。
4. 首次 versionName 使用同名 Tag/Release。修复复用原 Release，保留原 Tag，不移动或强推。原 Tag 指向首次发布代码，修复实际提交写入元数据与发布说明。同名高 code 提示为修复构建。APK 名包含版本与 code。
5. 脚本先上传新 APK，再替换 update.json，下载核对线上 APK/元数据后才删除旧 APK，并设为 latest 正式版。不可变 Release 或无法替换附件时停止说明。脚本使用本地文件锁和 GitHub 临时锁分支禁止并发；若崩溃留下锁，先确认没有运行中的发布，再清理锁，不得自动抢占。
6. 失败重试直接执行 publish，复用原构建和状态，不再次递增；禁止覆盖同名不同内容资产。历史无元数据兼容读取历史 APK；无法确定 code 或签名就停止，不猜测。签名与历史不符也停止，明确本项目使用 debug 签名。
7. 返回 APK 路径、versionName/code、commit、SHA-256、签名验证与 Release 链接。提醒旧版本需要先手动安装带检查更新功能的新包。没有设备时如实列出未验证的覆盖安装与线上交互。
