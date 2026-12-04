# 版本备份

| 文件 | 来源 | 说明 |
|---|---|---|
| `solidworks-cad-automation-zh-v1.9.7-7a99b45.zip` | 1.10.0 发布前 GitHub 上的最新版本（1.9.7，提交 `7a99b45`） | 当前发布前的完整源码快照 |
| `solidworks-cad-automation-zh-v1.9.2-c8edf332.zip` | 1.9.3 发布时 GitHub 上的最新版本（1.9.2，提交 `c8edf332`） | 更早的历史快照 |

ZIP 由 `git archive HEAD` 生成，不包含 Git 历史。

恢复方法：检出对应提交，把该 ZIP 解压覆盖即可得到当时的原始文件；或用 `git clone` + `git checkout <提交>` 取得完整历史版本。

说明：MANIFEST.json 会对本目录的 zip 计算 SHA256（逐字节），因此这些文件是发布内容的一部分，不要在线修改或重新压缩。
