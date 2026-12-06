# Kyocera DIAG Shell 取扱説明書

## 1. はじめに

このツールは、PCから対応端末のDIAG接続を利用するPythonプログラムです。

**通常起動すると、端末のFactory Modeフラグを `0x04` に書き換えます。** 既存値に `0x04` を追加するのではなく、フラグ全体を `0x04` に置き換えます。元の値を失う可能性があるため、動作を理解してから実行してください。

## 2. 準備・インストール

### Windows

1. Python 3をインストールします。インストール時に `Add Python to PATH` を有効にしてください。
2. PowerShellを開き、次を実行します。

```powershell
py -3 -m pip install --upgrade pip
py -3 -m pip install pyusb pyserial
```

3. DIAG対応端末をUSBで接続します。

### Linux

Python 3とlibusbを用意します。Debian / Ubuntu系では次のコマンドを使用できます。

```bash
sudo apt update
sudo apt install python3 python3-venv libusb-1.0-0
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install pyusb pyserial
```

以後、実行前に作成した仮想環境を有効にしてください。USBへのアクセスが拒否される場合は、USBデバイスの権限やudev設定を確認してください。

## 3. 起動方法

Pythonファイルを保存したフォルダーでターミナル／PowerShellを開きます。以下の `kyocera_diag.py` は実際のファイル名に置き換えてください。

**Windows**

```powershell
py -3 .\kyocera_diag.py
```

**Linux**

```bash
python3 ./kyocera_diag.py
```

Windowsでは、まずDIAGシリアルポートを自動検索し、見つからない場合にUSB接続を試します。LinuxではUSB接続を試します。

接続に成功すると、デバイス名と接続方式が表示されます。通常起動では、現在のフラグをバックアップした後、`0x04` の書き込みを試みます。

## 4. 起動オプション

| オプション | 説明 |
|---|---|
| `--shell` | 通常処理の後にDIAGシェルを開く |
| `--port COM18` | 使用するDIAGシリアルポートを指定する。例は `COM18` |
| `--baud 115200` | シリアル通信速度を指定する。既定値は `115200` |
| `--usb` | WindowsでUSB/libusb接続を強制する |
| `--restore` | バックアップしたフラグを端末へ復元する |
| `--file FILE` | 復元に使うバックアップファイルを指定する。`--restore` と併用する |
| `-h` / `--help` | オプション一覧を表示する |

### よく使う起動例

DIAGシェルも開く：

```powershell
py -3 .\kyocera_diag.py --shell
```

COMポートを指定する：

```powershell
py -3 .\kyocera_diag.py --port COM18
```

COMポートを指定してシェルを開く：

```powershell
py -3 .\kyocera_diag.py --port COM18 --shell
```

USB/libusb接続を強制する（Windows）：

```powershell
py -3 .\kyocera_diag.py --usb
```

最新のバックアップから復元する：

```powershell
py -3 .\kyocera_diag.py --restore
```

ファイルを指定して復元する：

```powershell
py -3 .\kyocera_diag.py --restore --file "factory_mode_backup_20261203_180000_123456.json"
```

## 5. DIAGシェルの操作

シェルを使うには、起動時に `--shell` を付けます。

```text
diag:/#
```

入力できる主な操作：

| 入力 | 動作 |
|---|---|
| `pwd` | 現在の端末側ディレクトリを表示 |
| `cd /data` | 端末側のディレクトリを変更 |
| `cd ..` | 1つ上のディレクトリへ移動 |
| `cd /` | ルートディレクトリへ移動 |
| `clear` | PC側の画面表示を消去 |
| `exit` / `quit` | シェルを終了 |
| `source ファイル名` | PC上のテキストファイルに記述したコマンドを実行 |
| `. ファイル名` | `source` と同じ |

通常の端末コマンドは、そのまま入力して実行します。`source` で指定するファイルは、PC上にあるファイルです。

シェルは `Ctrl+C` でも終了できます。端末側で実行中の処理を中断できるとは限りません。

## 6. バックアップと復元

### バックアップ

通常起動時、現在のフラグを読み取れた場合は、自動でJSONファイルに保存します。

- 保存先：Pythonファイルと同じフォルダー
- ファイル名：`factory_mode_backup_日時.json`
- 保存内容：日時、フラグ値、16進数表記

バックアップファイルは削除せず、安全な場所にもコピーして保管してください。

### 復元

最新のバックアップを使う場合：

```powershell
py -3 .\kyocera_diag.py --restore
```

使用するファイルを指定する場合：

```powershell
py -3 .\kyocera_diag.py --restore --file "バックアップファイル.json"
```

復元時には、まず現在のフラグを読み取り、成功した場合は復元前の状態も `factory_mode_restore_backup_日時.json` として保存します。その後、指定されたバックアップの値を書き込みます。

`--restore` を付けた場合、通常起動時の `0x04` 書き込みは行いません。復元モードでは `--shell` を付けてもシェルは起動しません。

## 7. 接続できないとき

| 表示・症状 | 確認すること |
|---|---|
| デバイスが見つからない | USBケーブル、端末のDIAG接続状態、VID/PIDを確認 |
| USB接続エラー | Windowsはドライバーとlibusb、LinuxはlibusbとUSB権限を確認 |
| COMポートが見つからない | デバイスマネージャーでDIAGポート番号を確認し、`--port COM番号` を指定 |
| `No module named 'usb'` | `pyusb` がインストールされているか確認 |
| `No module named 'serial'` | シリアル接続時は `pyserial` をインストール |
| フラグを読み取れない | 端末がDIAGコマンドに応答する状態か、接続先が正しいか確認 |

WindowsでCOMポートを使う例：

```powershell
py -3 .\kyocera_diag.py --port COM18
```

## 8. 使用上の注意

- 対象端末と接続先を確認してから実行してください。
- 通常起動はFactory Modeフラグを書き換えます。確認だけを行う読み取り専用モードではありません。
- `0x04` は既存フラグとのOR処理ではなく、フラグ全体への代入です。
- 復元前に、使用するバックアップファイルが対象端末のものか確認してください。
- 書き込み中・復元中はUSBケーブルを抜いたり、端末の電源を切ったりしないでください。
- このツールは、すべての端末やDIAG実装での動作を保証するものではありません。
