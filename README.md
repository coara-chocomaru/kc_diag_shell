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

このツールは ADB クライアントではありません。端末側に対応する DIAG インターフェースと DIAG コマンド処理が存在し、ホスト PC からアクセスできる必要があります。

## 動作環境

- Python 3
- Windows または Linux
- 対象端末の DIAG USB インターフェース、または DIAG シリアルポート

Python のバージョンは、利用する OS と依存パッケージに適合する現行の Python 3 を推奨します。ソースコードの実行環境すべてでの互換性を保証するものではありません。

### Python パッケージ

| パッケージ | 用途 | 必須条件 |
|---|---|---|
| `pyusb` | USB/libusb 接続 | USB 接続時 |
| `pyserial` | DIAG シリアル接続、COM ポート検出 | シリアル接続時 |

USB 接続には、Python パッケージのほかに OS 用の **libusb 1.0** ランタイムも必要です。

## インストール

### Windows

Python 3 をインストールした後、PowerShell またはコマンドプロンプトで実行します。

```powershell
py -m pip install pyusb pyserial
```

USB/libusb 接続を利用する場合は、`libusb-1.0.dll` を別途用意し、Python から読み込める場所に配置してください。スクリプトはスクリプトの配置先、カレントディレクトリ、Python の実行環境に関連するディレクトリなどから DLL を検索します。

DIAG インターフェースを USB/libusb で開くには、対象インターフェースに対応した WinUSB/libusb 用ドライバーが必要になる場合があります。ドライバーを変更する場合は、対象の DIAG インターフェースを正しく選択してください。誤ったインターフェースのドライバーを変更すると、端末のほかの USB 機能に影響する可能性があります。

Windows では、通常の起動時に DIAG COM ポートを自動検出してシリアル接続を優先します。COM ポートを明示する場合は [`--port`](#オプション一覧) を使用してください。

### Ubuntu / Debian 系 Linux

システムのパッケージ管理機能で Python と libusb ランタイムを用意します。

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip libusb-1.0-0
```

プロジェクトディレクトリで仮想環境を作成し、依存パッケージをインストールします。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install pyusb pyserial
```

USB デバイスへのアクセス権限がない場合は、udev ルールやユーザー権限を確認してください。シリアル接続の場合は、対象ポート（例: `/dev/ttyUSB0`）へのアクセス権限も必要です。権限の設定方法はディストリビューションと端末の USB ID によって異なります。

## 接続方法

このスクリプトは次の USB Vendor ID / Product ID を検索します。

| VID | PID |
|---|---|
| `05C6` | `9091` |
| `0482` | `0A8D` |

### 自動接続

```bash
python diag_shell.py --shell
```

接続方式の選択は OS とオプションによって異なります。

- **Windows（通常）**: `pyserial` が利用可能な場合、該当する DIAG シリアルポートを先に検索します。見つからなければ USB/libusb を試し、その後シリアルポートを再検索します。
- **Linux（通常）**: USB/libusb を先に試し、USB 接続が成立しなければ DIAG シリアルポートを検索します。
- **`--usb` 指定時**: USB/libusb 接続を強制し、シリアル接続へフォールバックしません。
- **`--port` 指定時**: 指定されたシリアルポートへ接続します。

### シリアルポートを指定

Windows:

```powershell
py diag_shell.py --port COM18 --baud 115200 --shell
```

Linux:

```bash
python diag_shell.py --port /dev/ttyUSB0 --baud 115200 --shell
```

`115200` は既定のボーレートです。端末側の DIAG シリアル設定と一致させてください。

### USB/libusb を強制

```bash
python diag_shell.py --usb --shell
```

Windows で `--usb` を指定すると、通常起動時に行うシリアルポート優先の検索を行わず、USB/libusb 接続を試します。

## 使い方

### 1. シェルを起動

```bash
python diag_shell.py --shell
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
diag:/# uname -a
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

### コマンド例

```sh
id
getprop
getprop ro.build.fingerprint
uname -a
ls -la /data/local/tmp
cat /proc/cmdline
mount
```

端末側のシェルで解釈できるコマンドを使用してください。コマンドの実行権限や利用可能なオプションは端末ごとに異なります。

### PC 上のスクリプトを実行

例えば、PC 上に `inspect.sh` を作成します。

```sh
id
getprop ro.build.fingerprint
uname -a
cat /proc/cmdline
```

DIAG シェル内で次のように実行します。

```text
diag:/# source inspect.sh
```

または

```text
diag:/# . inspect.sh
```

この機能は **PC 上のファイルを Python が読み込み、その内容を DIAG 経由で端末へ送信する** 仕組みです。`source` の後ろに指定するファイルは、DIAG シェルを起動した PC 側から参照できるファイルです。

## dmesg の取得

対話型 DIAG シェルで通常の `dmesg` コマンドを実行すると、スナップショット方式で取得します。

```sh
dmesg
```

ツールは端末側で一時ファイルに出力を保存し、サイズを確認した後、`dd` を使って分割転送します。転送データのサイズを検証し、必要に応じてチャンクサイズを小さくして再試行します。取得後は一時ファイルの削除を試みます。

現在の実装上の主な制限は次のとおりです。

- 取得上限: **4 MiB**
- 通常の転送チャンク: **4096 bytes**
- 転送時の最小チャンク: **1024 bytes**
- 一時ファイルの保存先: `/data/local/tmp`
- 端末側で `wc` と `dd` が利用でき、保存先へ書き込める必要がある

対話型シェルでは取得データを受信しながら表示します。通常のコマンド実行やスクリプトからの呼び出しでは、取得結果を受信してから表示・返却します。

`dmesg -w` / `dmesg --follow` などの継続監視オプションは、スナップショット取得の対象外です。リアルタイムの追従表示を保証する機能ではありません。また、パイプやリダイレクトなどを付けた `dmesg` コマンドも専用スナップショット処理の対象外となり、通常のコマンド経路で実行されます。

## バックアップと復元

### 自動バックアップ

通常起動時に Factory Mode フラグの読み取りに成功すると、スクリプトと同じディレクトリに次の形式で JSON ファイルを作成します。

```text
factory_mode_backup_YYYYMMDD_HHMMSS_microseconds.json
```

バックアップには日時、10 進数のフラグ値、16 進数表記が保存されます。

例:

```json
{
  "timestamp": "2026-01-01T12:34:56.123456",
  "flags": 12,
  "flags_hex": "0x0000000c"
}
```

上記は形式を示すサンプルです。実際の値は接続した端末から読み取った値になります。

### 最新のバックアップから復元

```bash
python diag_shell.py --restore
```

`--file` を省略すると、スクリプトと同じディレクトリにある `factory_mode_backup_*.json` から更新日時が最も新しいファイルを選択します。`--file` に相対パスを指定した場合は、スクリプトの配置先ではなく、コマンドを実行した PC 側のカレントディレクトリを基準に解決します。

### バックアップファイルを指定して復元

```bash
python diag_shell.py --restore --file factory_mode_backup_20261206_120000_123456.json
```

復元処理では、まず現在のフラグを読み取り、成功した場合は復元前の状態を次の形式で別途保存します。

```text
factory_mode_restore_backup_YYYYMMDD_HHMMSS_microseconds.json
```

その後、指定したバックアップの値を書き込み、再読み取りを試みます。復元元ファイルは削除されません。

`--restore` は通常起動処理とは別の経路です。このモードでは `0x04` の通常書き込みや対話型シェルの起動は行いません。

> [!IMPORTANT]
> バックアップファイルは端末ごとに管理してください。別の端末や異なるファームウェアのバックアップを復元すると、予期しない動作につながる可能性があります。復元前に JSON 内の `flags_hex` と対象端末を確認してください。

## オプション一覧

| オプション | 説明 |
|---|---|
| `--shell` | 対話型 DIAG シェルを開く |
| `--port PORT` | DIAG シリアルポートを指定（例: `COM18`, `/dev/ttyUSB0`） |
| `--baud BAUD` | シリアル通信速度を指定（既定値: `115200`） |
| `--usb` | USB/libusb 接続を強制し、シリアル接続へのフォールバックを無効化 |
| `--debug` | DIAG 受信フレームとシェル応答の解析情報を標準エラー出力へ表示 |
| `--restore` | バックアップした Factory Mode フラグを復元 |
| `--file FILE` | `--restore` で使用するバックアップファイルを指定。省略時は最新のバックアップ |
| `-h`, `--help` | ヘルプを表示 |

### よく使う実行例

```bash
# 自動接続してシェルを起動
python diag_shell.py --shell

# COM ポートを指定して接続
python diag_shell.py --port COM18 --shell

# Linux のシリアルポートを指定
python diag_shell.py --port /dev/ttyUSB0 --shell

# USB/libusb 接続を強制
python diag_shell.py --usb --shell

# DIAG フレームのデバッグ情報を表示
python diag_shell.py --shell --debug

# 最新バックアップから復元
python diag_shell.py --restore

# バックアップファイルを指定して復元
python diag_shell.py --restore --file factory_mode_backup_YYYYMMDD_HHMMSS_microseconds.json

# 使用可能なオプションを表示
python diag_shell.py --help
```

## トラブルシューティング

### デバイスが見つからない

1. 端末が DIAG インターフェースを公開していることを確認します。
2. USB ケーブルがデータ通信に対応していることを確認します。
3. Windows はデバイスマネージャーで DIAG COM ポートを確認します。
4. Linux は `lsusb` で `05c6:9091` または `0482:0a8d` が見えるか確認します。
5. シリアル接続の場合は、指定した COM ポートまたは `/dev/ttyUSB*` が正しいか確認します。

### `pyusb` / `libusb` 関連のエラー

```bash
python -m pip show pyusb
```

USB 接続では `pyusb` と OS 側の libusb 1.0 ランタイムの両方が必要です。Windows は `libusb-1.0.dll` の配置と、対象インターフェースのドライバーを確認してください。シリアル接続だけを使う場合は `pyserial` と正しいポート指定を確認してください。

### Linux で Permission denied になる

USB デバイスまたはシリアルデバイスへのアクセス権限を確認してください。USB の場合は udev ルール、シリアルの場合は `/dev/ttyUSB*` などの所有者・グループを確認します。権限設定は対象デバイスに限定し、内容を理解したうえで行ってください。

### シリアルポートを自動検出できない

ポート名を明示します。

```bash
python diag_shell.py --port /dev/ttyUSB0 --shell
```

Windows の例:

```powershell
py diag_shell.py --port COM18 --shell
```

自動検出は USB ID とポート説明などを使って候補を探します。環境によっては自動検出条件に一致しないため、手動指定が必要です。

### DIAG 応答がタイムアウトする

- 端末が DIAG コマンドに応答できる状態か確認します。
- 別の DIAG ツールが同じインターフェースや COM ポートを使用していないか確認します。
- シリアル接続ではボーレートが端末側の設定と一致しているか確認します。
- `--debug` を付けて、受信フレーム数・一致数・不正フレーム数などを確認します。

応答が完了していない場合、スクリプトは通信状態を安全に扱うため対話型シェルを終了します。タイムアウト後に同じセッションをそのまま使い続ける設計ではありません。

### dmesg の取得に失敗する

- `/data/local/tmp` が存在し、DIAG シェルから書き込めることを確認します。
- 端末側に `wc` と `dd` が存在することを確認します。
- 出力が 4 MiB を超えていないか確認します。
- USB またはシリアル通信が途中で切断されていないか確認します。

## 安全上の注意

- このツールは端末の DIAG インターフェースへ直接コマンドを送信します。対象端末の所有者または管理者の許可を得て使用してください。
- **`--restore` なしの起動は Factory Mode フラグを `0x00000004` に置き換えます。** `--shell` の有無はこの書き込みに影響しません。
- フラグの自動バックアップは、起動時の読み取りに成功した場合のみ作成されます。バックアップが存在することを確認してから変更後の操作を進めてください。
- Factory Mode フラグの意味や `kcpermissive` の挙動は、端末・SoC・ファームウェアの実装に依存します。このツールは端末側での効果を保証しません。
- `dmesg` には端末の内部情報が含まれる場合があります。ログを公開する前に、個人情報・シリアル番号・認証情報などが含まれていないか確認してください。
- `--debug` は受信フレームの一部を 16 進数で表示します。デバッグログを共有する場合も内容を確認してください。
- 重要なデータがある端末や、復旧手段のない端末では使用しないでください。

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
