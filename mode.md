# sys.usb.config に diag を含めたときの VID/PID 確認

`sys.usb.config` に `diag` を含む状態へ切り替えた際の VID/PID と、`diag_shell.py` 側の対応メモ。

> - `sys.usb.config` を変更すると **ADB が一時的に切断されるのでlsusbなどで確認して下さい**。
> - 使用できる値は端末実装に依存する。`vendor/etc/init/` などにある`init.kc.usb.rc`）を必ず確認すること。
> - 変更は端末固有の脆弱性などを把握・活用したうえで行うこと。

---

## 1. VID/PID 一覧（確認例）

| 切り替え方法 | 設定値 | VID:PID |
|---|---|---|
| setprop（qfunc モード） | `persist.vendor.qfunc.mode=1` | `05C6:9091` |
| Java（qfunc モード） | `rw_qfunc_mode=1` | `05C6:9091` |
| setprop（sys.usb.config） | `mass_storage,diag,modem,adb` | `0482:0a7a` |
| setprop（sys.usb.config） | `rndis,diag,modem,none,adb` | `0482:0a8d` |

> 端末・ファームウェアにより値は異なる場合があります🙇💦

---

## 2. 切り替えの種類

### 2.1 qfunc モード（setprop）

```bash
setprop persist.vendor.qfunc.mode 1
# → 05C6:9091
```

### 2.2 qfunc モード（Java 側）

`jp.kyocera.internal.clomask.Transfer,をリフレクションで叩き `rw_qfunc_mode` を `1` にすると `05C6:9091` になる。

```bash
private static final String KEY_RW_QFUNC_MODE = "rw_qfunc_mode";
private static final String VALUE_BYPASS = "1";  // qfunc モード有効化（05C6:9091 になる）
```

- [java](./rw_qfunc/)
- 端末のpolicyによってはrootが無いと無理なので限定された端末になります。

### 2.3 sys.usb.config 直接変更

```bash
# mass_storage,diag,modem,adb → 0482:0a7a
setprop sys.usb.config mass_storage,diag,modem,adb

# rndis,diag,modem,none,adb → 0482:0a8d
setprop sys.usb.config rndis,diag,modem,none,adb
```

> 使用できる値は `init.kc.usb.rc` を必ず確認すること。

---

## 3. 切り替え後の VID/PID 確認

```bash
# Linux
lsusb

# win
デバイスマネージャーのCOMポートに(Qualcomm HS-USB)などがあるか確認。
```



## 4. トラブルシュート

| 症状 | 原因候補 | 対処 |
|---|---|---|
| `setprop` しても VID/PID が変わらない | 端末が該当コンフィグ未対応 | `init.kc.usb.rc` の定義を確認し、使用可能な値に変更 |
| `diag_shell.py` がデバイスを見つけられない | VID/PID 不一致 | `lsusb` で実値を確認し、diag_shell側のvidとpidを更新 |
| qfunc モードから戻らない | `persist.*` の永続化 | `setprop persist.vendor.qfunc.mode 0` で戻す |

---
