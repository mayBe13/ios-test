# samples：判读脚本的真实输入样例

这两个文件是**合成样本**，不是真机数据，用来验证 `tools/check_result.py` 在"人手动复制保存"的真实条件下不误判。

| 文件 | 内容 |
| --- | --- |
| `first.txt` | 首次装机那次的复制文本（build 26，启动 1 次，无记录），带 UTF-8 BOM + CRLF |
| `after.txt` | 7 天后重签的复制文本（build 40，启动 4 次，记录 2 行，到期时间往后跳 7 天） |

它们刻意按 Windows 上最容易出问题的写法存盘（PowerShell 5 / 记事本默认写 BOM）。曾经的坑：`check_result.py` 用 `utf-8` 读，BOM 会粘在第一行 `bundle:` 前面，导致 bundle id 判成 `None`、整份快照被误判 FAIL——真机上第一次用就会碰上。现在读文件改成 `utf-8-sig`，BOM 无所谓。

自己验一遍：

```powershell
python tools\check_result.py samples\first.txt                                  # 应 7/7 PASS
python tools\check_result.py --before samples\first.txt --after samples\after.txt  # 应判"覆盖安装（数据没丢）"
```

想一口气跑完本机所有自检：

```powershell
python tools\selftest.py --ipa ..\IOSTest-unsigned.ipa --commit <短哈希> --build <N>
```
