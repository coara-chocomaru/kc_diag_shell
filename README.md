# Kyocera DIAG Shell

Android 端末の DIAG インターフェースを使用して、ホスト PC から DIAG shell を実行するための Python ツールです。

USB/libusb または DIAG シリアルポートを通じて端末へ接続し、端末側でコマンドを実行できます。起動時には Factory Mode フラグの読み取り・バックアップと `kcpermissive` フラグの書き込みを試みます。また、保存したバックアップからフラグを復元できます。

## 目次

- [主な機能](#主な機能)
- [動作環境](#動作環境)
- [インストール](#インストール)
- [接続方法](#接続方法)
- [使い方](#使い方)
- [DIAG シェルの操作](#diag-シェルの操作)
- [dmesg の取得](#dmesg-の取得)
- [バックアップと復元](#バックアップと復元)
- [オプション一覧](#オプション一覧)
- [トラブルシューティング](#トラブルシューティング)
- [安全上の注意](#安全上の注意)
- [技術情報](#技術情報)

## 主な機能

- USB/libusb による DIAG 接続
- DIAG シリアルポートによる接続
- Windows での DIAG COM ポート自動検出
- USB 接続に失敗した場合のシリアル接続へのフォールバック（`--usb` 指定時を除く）
- Factory Mode フラグの読み取り
- 実行前の Factory Mode フラグの JSON バックアップ
- `kcpermissive` フラグ（`0x04`）の書き込み
- バックアップファイルを指定した Factory Mode フラグの復元
- 対話型 DIAG シェル
- 作業ディレクトリを維持する `cd` / `pwd`
- PC 上のシェルスクリプトを端末へ送信して実行する `source` / `.`
- `dmesg` のスナップショット取得と分割転送
- `--debug` による DIAG フレームおよび応答情報の表示

## 動作環境

- Python 3
- Windows または Linux

### Python パッケージ

| パッケージ | 用途 | 必須条件 |
|---|---|---|
| `pyusb` | USB/libusb 接続 | USB 接続時 |
| `pyserial` | DIAG シリアル接続、COM ポート検出 | シリアル接続時 |


## インストール

### Windows

Python 3 をインストールした後、PowerShell またはコマンドプロンプトで実行します。

```powershell
py -m pip install pyusb pyserial
```

Windows では、COM ポートを明示する必要があります [`--port`](#オプション一覧) を使用してください。

### Ubuntu / Debian 系 Linux

システムのパッケージ管理機能で Python と libusb ランタイムを用意します。

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip libusb-1.0-0
```

## 接続方法

このスクリプトは次の USB Vendor ID / Product ID を検索します。

| VID | PID |
|---|---|
| `05C6` | `9091` |
| `0482` | `0A8D` |

- ※vidとpidは端末実装や環境に合わせて変更して下さい。

### シリアルポートを指定

Windows:

```powershell(例)
py diag_shell.py --port COM18 --shell
```

Linux:

```bash
sudo env "PATH=$PATH" python3 diag_shell.py --shell
```

### USB/libusb を強制

```bash
sudo env "PATH=$PATH" python3 diag_shell.py --usb --shell
```

Windows で `--usb` を指定すると、通常起動時に行うシリアルポート優先の検索を行わず、USB/libusb 接続を試します。

## 使い方

### 1. シェルを起動

```bash
sudo env "PATH=$PATH" python3 diag_shell.py --shell
```

接続に成功すると、検出したデバイスまたはポートの情報が表示されます。その後、通常起動時の処理として次の操作が行われます。

1. 現在の Factory Mode フラグを読み取る
2. 読み取りに成功した場合、スクリプトと同じディレクトリに JSON バックアップを保存する
3. Factory Mode フラグへ `0x00000004` を書き込む
4. 書き込み後のフラグを再読み取りする
5. `--shell` が指定されていれば対話型シェルを開始する

フラグの読み取りに失敗した場合、バックアップは作成されません。その場合でも、通常起動処理は `0x04` の書き込みを試みます。

### 2. コマンドを実行

起動後は `diag:/#` のようなプロンプトが表示されます。入力したコマンドは端末側で実行されます。

```text
[DIAG シェル]
  現在のディレクトリ: /
  終了: Ctrl+C または 'exit'

diag:/# getprop ro.build.version.release
...
diag:/# pwd
/
diag:/# exit
```

表示される内容や実行できるコマンドは、端末の Android バージョン、DIAG 側の実行権限、搭載コマンド、SELinux ポリシーなどに依存します。

### 3. シェルを終了

```text
exit
```

または

```text
quit
```

`Ctrl+C` でも終了できます。通信応答のタイムアウトや中断が発生した場合、応答途中の DIAG 通信を誤って再利用しないよう、シェルを終了する動作になっています。

## DIAG シェルの操作

### 基本操作

| コマンド | 説明 |
|---|---|
| `pwd` | ツールが管理している端末側の作業ディレクトリを表示 |
| `cd /path` | 作業ディレクトリを変更 |
| `cd ..` | 1 つ上のディレクトリへ移動 |
| `cd` | `/` へ移動 |
| `exit` / `quit` | 対話型シェルを終了 |
| `source ファイル名` | PC 上のスクリプトファイルを読み込み、端末側で実行 |
| `. ファイル名` | `source` と同様 |

`cd` はツール側で作業ディレクトリを管理し、各コマンドの前に端末側の `cd` を付けて実行します。実際にコマンドが成功するかどうかは、端末側のパスと権限に依存します。


## dmesg の取得

対話型 DIAG シェルで通常の `dmesg` コマンドを実行すると、スナップショット方式で取得します。

```sh
dmesg
```

ツールは端末側で一時ファイルに出力を保存し、サイズを確認した後、`dd` を使って分割転送します。転送データのサイズを検証し、必要に応じてチャンクサイズを小さくして再試行します。取得後は一時ファイルを削除します。

現在の実装上の主な制限は次のとおりです。

- 取得上限: **4 MiB**
- 通常の転送チャンク: **4096 bytes**
- 転送時の最小チャンク: **1024 bytes**
- 一時ファイルの保存先: `/data/local/tmp`
- 端末側で `wc` と `dd` が利用でき、保存先へ書き込める必要がある

対話型シェルでは取得データを受信しながら表示します。通常のコマンド実行やスクリプトからの呼び出しでは、取得結果を受信してから表示・返却します。

## バックアップと復元

### 自動バックアップ

通常起動時に Factory Mode フラグの読み取りに成功すると、スクリプトと同じディレクトリに次の形式で JSON ファイルを作成します。

```text
factory_mode_backup_YYYYMMDD_HHMMSS_microseconds.json
```
例:

```json
{
  "timestamp": "2026-01-01T12:34:56.123456",
  "flags": 12,
  "flags_hex": "0x00000000"
}
```

### バックアップファイルを指定して復元

```bash
sudo env "PATH=$PATH" python3 diag_shell.py --restore --file factory_mode_backup_20261206_120000_123456.json
```

復元処理では、まず現在のフラグを読み取り、成功した場合は復元前の状態を次の形式で別途保存します。

```text
factory_mode_restore_backup_YYYYMMDD_HHMMSS_microseconds.json
```

その後、指定したバックアップの値を書き込み、再読み取りを試みます。復元元ファイルは削除されません。

`--restore` は通常起動処理とは別の経路です。このモードでは `0x04` の通常書き込みや対話型シェルの起動は行いません。


## オプション一覧

| オプション | 説明 |
|---|---|
| `--shell` | 対話型 DIAG シェルを開く |
| `--port PORT` | DIAG シリアルポートを指定（例: `COM18`, `/dev/ttyUSB0`） |
| `--baud BAUD` | シリアル通信速度を指定（既定値: `115200`） |
| `--usb` | USB/libusb 接続を強制し、シリアル接続へのフォールバックを無効化 |
| `--restore` | バックアップした Factory Mode フラグを復元 |
| `--file FILE` | `--restore` で使用するバックアップファイルを指定。省略時は最新のバックアップ |
| `-h`, `--help` | ヘルプを表示 |

## トラブルシューティング

### デバイスが見つからない

1. 端末が DIAG インターフェースを公開していることを確認します。
2. USB ケーブルがデータ通信に対応していることを確認します。
3. Windows はデバイスマネージャーからQualcommのCOM ポートを確認します
4. Linux は `lsusb` で `05c6:9091` または `0482:0a8d` が見えるか確認します。


### dmesg の取得に失敗する

- `/data/local/tmp` が存在し、DIAG シェルから書き込めることを確認します。
- 端末側に `wc` と `dd` が存在することを確認します。
- 出力が 4 MiB を超えていないか確認します。
- USB またはシリアル通信が途中で切断されていないか確認します。


## 技術情報

| 項目 | 実装値・仕様 |
|---|---|
| DIAG USB VID/PID | `05C6:9091`, `0482:0A8D` |
| Factory Mode 読み取りコマンド | `0x20C1` |
| Factory Mode 書き込みコマンド | `0x20C0` |
| `kcpermissive` フラグ値 | `0x04` |
| Shell コマンド ID | `0x2081` |
| Reboot コマンド定数 | `0x2012` |
| Block device コマンド定数 | `0x2000` |
| シリアル通信の既定速度 | `115200 baud` |
| DIAG フレーミング | HDLC 形式、CRC16 |
| Shell 応答データ領域 | 1 パケットあたり 1024 bytes |
| Shell コマンドの最大エンコード長 | ラッパーを含め 1023 bytes |
| 通常 Shell コマンドの応答待ち時間 | 60 秒 |
| dmesg 取得上限 | 4 MiB |
