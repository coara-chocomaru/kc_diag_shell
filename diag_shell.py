#!/usr/bin/env python3
import sys
import codecs
import time
import struct
import argparse
import os
import posixpath
import shlex
import json
import uuid
from datetime import datetime
from pathlib import Path

try:
    import usb.core
    import usb.util
    USB_AVAILABLE = True
    USB_IMPORT_ERROR = None
except ImportError as _usb_import_error:
    USB_AVAILABLE = False
    USB_IMPORT_ERROR = _usb_import_error

    class _USBTimeoutError(TimeoutError):
        pass

    class _USBError(Exception):
        pass

    class _USBCoreFallback:
        USBTimeoutError = _USBTimeoutError
        USBError = _USBError

    class _USBUtilFallback:
        ENDPOINT_OUT = 0
        ENDPOINT_IN = 0x80

    class _USBFallback:
        core = _USBCoreFallback()
        util = _USBUtilFallback()

    usb = _USBFallback()


def _prepare_console_streams():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


_WINDOWS_DLL_DIRECTORY_HANDLES = []


def _prepare_windows_usb_backend():
    if os.name != "nt" or not USB_AVAILABLE:
        return
    try:
        import usb.backend.libusb1 as libusb1_backend
    except Exception:
        return
    real_get_backend = libusb1_backend.get_backend
    search_dirs = (
        Path(__file__).resolve().parent,
        Path.cwd(),
        Path(sys.prefix),
        Path(sys.prefix) / "Library" / "bin",
        Path(sys.prefix) / "DLLs",
        Path(sys.executable).resolve().parent,
    )

    def find_windows_libusb(_name):
        for directory in search_dirs:
            candidate = directory / "libusb-1.0.dll"
            if candidate.is_file():
                if hasattr(os, "add_dll_directory"):
                    try:
                        _WINDOWS_DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(directory)))
                    except OSError:
                        pass
                return str(candidate)
        return "libusb-1.0.dll"

    def get_backend(find_library=None):
        def resolve_library(name):
            found = find_windows_libusb(name)
            if found != "libusb-1.0.dll":
                return found
            if find_library is not None:
                try:
                    resolved = find_library(name)
                    if resolved:
                        return resolved
                except Exception:
                    pass
            return found

        return real_get_backend(find_library=resolve_library)

    libusb1_backend.get_backend = get_backend


_prepare_console_streams()
if os.name == "nt":
    _prepare_windows_usb_backend()

try:
    import readline
except ImportError:
    pass

USB_IDS = (
    (0x05C6, 0x9091),
    (0x0482, 0x0A8D),
    (0x0482, 0x0A7F),
    (0x0482, 0x0A7A),
    (0x0482, 0x0A79),
    (0x0482, 0x0A8C),
    (0x0482, 0x0A77),
    (0x0482, 0x0A78),
    (0x0482, 0x0A7D),
    (0x0482, 0x0A7E),
)

DIAG_SUBSYS_CMD_F = 0x4B
KDIAG_SUBSYS_ID = 0xFC
CMD_SHELL = 0x2081
CMD_REBOOT = 0x2012
CMD_BLOCKDEV = 0x2000
CMD_WRITE_FACTORY_MODE = 0x20C0
CMD_READ_FACTORY_MODE = 0x20C1
FACTORY_PERMISSIVE = 0x04

SUBCMD_OPEN = 0x0000
SUBCMD_WRITE = 0x0003
SUBCMD_CLOSE = 0x0001
O_WRONLY = 0x0001
O_CREAT = 0x0040
O_TRUNC = 0x0200

HDLC_FLAG = 0x7E
HDLC_ESC = 0x7D
HDLC_XOR = 0x20

BACKUP_PREFIX = "factory_mode_backup"
RESTORE_SAFETY_PREFIX = "factory_mode_restore_backup"
SHELL_RESPONSE_HEADER_SIZE = 9
SHELL_RESPONSE_DATA_SIZE = 0x400
SHELL_RESPONSE_PACKET_SIZE = SHELL_RESPONSE_HEADER_SIZE + SHELL_RESPONSE_DATA_SIZE
SHELL_COMMAND_MAX_SIZE = 0x3FF
ANDROID_SHELL_PATH = (
    "/system/bin",
    "/system/xbin",
    "/system/sbin",
    "/system_ext/bin",
    "/product/bin",
    "/vendor/bin",
    "/vendor/xbin",
    "/odm/bin",
    "/sbin",
    "/apex/com.android.runtime/bin",
    "/apex/com.android.art/bin",
)
SHELL_DUMP_MAX_SIZE = 4 * 1024 * 1024
SHELL_DUMP_TOTAL_TIMEOUT = 180.0
SHELL_DUMP_CAPTURE_TIMEOUT = 30.0
SHELL_DUMP_CHUNK_SIZE = 4096
SHELL_DUMP_MIN_CHUNK_SIZE = 1024
SHELL_DUMP_CHUNK_TIMEOUT = 12.0
SHELL_DUMP_MAX_CHUNK_RETRIES = 2
SHELL_COMMAND_TIMEOUT = 60.0
HDLC_BUFFER_MAX_SIZE = 65536


def _build_crc16_table():
    table = []
    for value in range(256):
        crc = value
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc & 0xFFFF)
    return tuple(table)


CRC16_TABLE = _build_crc16_table()


def crc16(data):
    crc = 0xFFFF
    for value in data:
        crc = (crc >> 8) ^ CRC16_TABLE[(crc ^ value) & 0xFF]
    return (~crc) & 0xFFFF


def hdlc_encode(payload):
    data = payload + struct.pack("<H", crc16(payload))
    frame = bytearray()
    for b in data:
        if b in (HDLC_FLAG, HDLC_ESC):
            frame.extend([HDLC_ESC, b ^ HDLC_XOR])
        else:
            frame.append(b)
    frame.append(HDLC_FLAG)
    return bytes(frame)


def hdlc_decode(frame):
    raw = frame[:-1] if frame.endswith(bytes([HDLC_FLAG])) else frame
    data = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == HDLC_ESC and i + 1 < len(raw):
            data.append(raw[i + 1] ^ HDLC_XOR)
            i += 2
        else:
            data.append(raw[i])
            i += 1
    if len(data) < 3:
        return None
    payload, rx_crc = data[:-2], struct.unpack("<H", data[-2:])[0]
    return bytes(payload) if crc16(payload) == rx_crc else None


def diag_header(cmd):
    return bytes([DIAG_SUBSYS_CMD_F, KDIAG_SUBSYS_ID, cmd & 0xFF, (cmd >> 8) & 0xFF])


def blockdev_header(subcmd):
    return struct.pack(
        "<BBBBH",
        DIAG_SUBSYS_CMD_F, KDIAG_SUBSYS_ID,
        CMD_BLOCKDEV & 0xFF, (CMD_BLOCKDEV >> 8) & 0xFF,
        subcmd,
    )


def transact(ep_out, ep_in, pkt, match_len=4, timeout=5.0):
    header = pkt[:match_len]
    ep_out.write(hdlc_encode(pkt))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        try:
            raw = ep_in.read(16384, timeout=min(500, max(1, int(remaining * 1000))))
        except usb.core.USBTimeoutError:
            continue
        payload = hdlc_decode(bytes(raw))
        if payload and payload[:match_len] == header:
            return payload
    return None


def claim_interface(dev, intf_num):
    try:
        if dev.is_kernel_driver_active(intf_num):
            dev.detach_kernel_driver(intf_num)
    except Exception:
        pass
    usb.util.claim_interface(dev, intf_num)


def release_interface(dev, intf_num):
    try:
        usb.util.release_interface(dev, intf_num)
    except Exception:
        pass


def _probe_device(dev):
    cfg = dev.get_active_configuration()
    candidates = []
    for intf in cfg:
        ep_out = None
        ep_in = None
        for ep in intf:
            if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT and (ep.bmAttributes & 0x03) == 0x02:
                ep_out = ep
            elif usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN and (ep.bmAttributes & 0x03) == 0x02:
                ep_in = ep
        if ep_out and ep_in and intf.bInterfaceSubClass != 0x42:
            candidates.append((intf.bInterfaceNumber, ep_out, ep_in))
    if not candidates:
        return None, None, None, None
    for intf_num, ep_out, ep_in in candidates:
        try:
            claim_interface(dev, intf_num)
            framed_ep_in = _UsbEndpointIn(ep_in)
            ok, _ = read_factory_flag(ep_out, framed_ep_in)
            release_interface(dev, intf_num)
            if ok:
                return dev, intf_num, ep_out, ep_in
        except Exception:
            release_interface(dev, intf_num)
            continue
    intf_num, ep_out, ep_in = candidates[0]
    return dev, intf_num, ep_out, ep_in


def find_best_interface():
    first_error = None
    for vid, pid in USB_IDS:
        try:
            dev = usb.core.find(idVendor=vid, idProduct=pid)
        except Exception as e:
            if first_error is None:
                first_error = e
            continue
        if not dev:
            continue
        try:
            result = _probe_device(dev)
        except Exception as e:
            if first_error is None:
                first_error = e
            continue
        if result[0] is not None:
            return result
    if first_error is not None:
        raise first_error
    return None, None, None, None


class _SerialEndpointOut:
    def __init__(self, ser):
        self._ser = ser

    def write(self, data):
        data = bytes(data)
        written = self._ser.write(data)
        self._ser.flush()
        if written != len(data):
            raise IOError(f"serial write incomplete: {written} of {len(data)} bytes")
        return written


class _SerialEndpointIn:
    def __init__(self, owner):
        self._owner = owner

    def read(self, size, timeout=500):
        owner = self._owner
        timeout = 0 if timeout is None else max(0, int(timeout))
        deadline = time.monotonic() + timeout / 1000.0
        while True:
            while owner._buf and owner._buf[0] == HDLC_FLAG:
                del owner._buf[0]
            end = owner._buf.find(HDLC_FLAG)
            if end >= 0:
                frame = bytes(owner._buf[:end + 1])
                del owner._buf[:end + 1]
                return frame
            if len(owner._buf) > HDLC_BUFFER_MAX_SIZE:
                owner._buf.clear()
                raise usb.core.USBError("serial DIAG frame exceeded the receive buffer limit")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise usb.core.USBTimeoutError("Operation timed out")
            serial_port = owner._ser
            try:
                waiting = int(getattr(serial_port, "in_waiting", 0) or 0)
            except (AttributeError, OSError, ValueError):
                waiting = 0
            read_size = max(1, min(size, waiting if waiting else min(256, size)))
            previous_timeout = serial_port.timeout
            serial_port.timeout = 0 if waiting else min(
                remaining,
                previous_timeout if previous_timeout is not None and previous_timeout > 0 else remaining,
            )
            try:
                chunk = serial_port.read(read_size)
            finally:
                serial_port.timeout = previous_timeout
            if chunk:
                owner._buf.extend(chunk)


class DiagSerial:
    def __init__(self, port, baudrate=115200):
        import serial

        self.port = port
        self.baudrate = baudrate
        self._ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=0.2,
            write_timeout=2.0,
        )
        self._buf = bytearray()
        self.ep_out = _SerialEndpointOut(self._ser)
        self.ep_in = _SerialEndpointIn(self)

    def close(self):
        try:
            self._ser.close()
        except Exception:
            pass


def find_serial_port():
    try:
        from serial.tools import list_ports
    except ImportError:
        return None

    ids = tuple(f"VID:PID={vid:04X}:{pid:04X}" for vid, pid in USB_IDS)
    try:
        ports = list(list_ports.comports())
    except Exception:
        return None
    for p in ports:
        hwid = (p.hwid or "").upper()
        desc = (p.description or "").upper()
        if any(i in hwid for i in ids) and "DIAG" in desc:
            return p.device
    for p in ports:
        hwid = (p.hwid or "").upper()
        if any(i in hwid for i in ids):
            return p.device
    return None


class _UsbEndpointIn:
    def __init__(self, endpoint):
        self._endpoint = endpoint
        self._buffer = bytearray()

    def read(self, size, timeout=500):
        timeout = 0 if timeout is None else max(0, int(timeout))
        deadline = time.monotonic() + timeout / 1000.0
        while True:
            while self._buffer and self._buffer[0] == HDLC_FLAG:
                del self._buffer[0]
            end = self._buffer.find(HDLC_FLAG)
            if end >= 0:
                frame = bytes(self._buffer[:end + 1])
                del self._buffer[:end + 1]
                return frame
            if len(self._buffer) > HDLC_BUFFER_MAX_SIZE:
                self._buffer.clear()
                raise usb.core.USBError("USB DIAG frame exceeded the receive buffer limit")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise usb.core.USBTimeoutError("Operation timed out")
            try:
                raw = self._endpoint.read(size, timeout=max(1, int(remaining * 1000)))
            except usb.core.USBTimeoutError:
                if time.monotonic() >= deadline:
                    raise
                continue
            if raw:
                self._buffer.extend(bytes(raw))


class _UsbDiag:
    def __init__(self, dev, intf_num, ep_out, ep_in):
        self._dev = dev
        self._intf = intf_num
        self.ep_out = ep_out
        self.ep_in = ep_in if isinstance(ep_in, _UsbEndpointIn) else _UsbEndpointIn(ep_in)
        try:
            product = usb.util.get_string(dev, dev.iProduct)
        except Exception:
            product = "?"
        try:
            sn = usb.util.get_string(dev, dev.iSerialNumber)
        except Exception:
            sn = "?"
        self.label = f"{product} (SN: {sn})"
        self.detail = f"IF#{intf_num} (USB/libusb)"
        claim_interface(dev, intf_num)

    def close(self):
        release_interface(self._dev, self._intf)


class _SerialDiag:
    def __init__(self, port, baudrate):
        self._ser = DiagSerial(port, baudrate)
        self.ep_out = self._ser.ep_out
        self.ep_in = self._ser.ep_in
        self.label = "Qualcomm HS-USB Diagnostics"
        self.detail = f"{port} @ {baudrate} (serial)"

    def close(self):
        self._ser.close()


def open_usb_transport():
    if not USB_AVAILABLE:
        raise RuntimeError(
            "PyUSB is not installed. Install pyusb and libusb, or specify a DIAG serial port with --port."
        ) from USB_IMPORT_ERROR
    dev, intf_num, ep_out, ep_in = find_best_interface()
    if not dev:
        return None
    return _UsbDiag(dev, intf_num, ep_out, ep_in)


def open_transport(args):
    if args.port:
        return _SerialDiag(args.port, args.baud)

    if not args.usb and os.name == "nt":
        port = find_serial_port()
        if port:
            print(f"[情報] Windows DIAG シリアルポート {port} を使用します。")
            return _SerialDiag(port, args.baud)

    if not USB_AVAILABLE and not args.usb:
        port = find_serial_port()
        if port:
            print(f"[情報] DIAG シリアルポート {port} を使用します。")
            return _SerialDiag(port, args.baud)

    try:
        transport = open_usb_transport()
        if transport is not None:
            return transport
    except usb.core.USBError as e:
        print(f"[警告] USB(libusb)接続に失敗: {e}")
        if args.usb:
            raise

    if not args.usb:
        port = find_serial_port()
        if port:
            print(f"[情報] DIAG シリアルポート {port} にフォールバックします。")
            return _SerialDiag(port, args.baud)

    return None




def write_shell_output(output):
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="replace")
    if not output:
        return
    sys.stdout.write(output)
    if not output.endswith(("\n", "\r")):
        sys.stdout.write("\n")
    sys.stdout.flush()


def _debug_diag_frame(raw, payload, index, expected_header):
    prefix = f"[DEBUG] RX#{index} raw={len(raw)}B"
    if payload is None:
        print(f"{prefix} invalid-frame raw={bytes(raw).hex()}", file=sys.stderr)
        return
    matched = payload[:4] == expected_header
    preview = payload[:96].hex()
    print(
        f"{prefix} payload={len(payload)}B matched={matched} "
        f"data={preview}{'...' if len(payload) > 96 else ''}",
        file=sys.stderr,
    )


def _prepare_diag_shell_command(cmd):
    if not isinstance(cmd, str):
        raise TypeError("shell command must be a string")
    path_value = ":".join(ANDROID_SHELL_PATH)
    path_setup = f'export PATH={path_value}"${{PATH:+:$PATH}}"; '
    wrapped = f"{path_setup}(\n{cmd}\n) 2>&1"
    encoded = wrapped.encode("utf-8", errors="replace")
    if len(encoded) > SHELL_COMMAND_MAX_SIZE:
        raise ValueError(
            f"DIAG shell command is too long after Android PATH and transport wrapping "
            f"({len(encoded)} bytes; maximum {SHELL_COMMAND_MAX_SIZE})"
        )
    return encoded


class DiagShellTimeoutError(TimeoutError):
    def __init__(self, message, output=b""):
        super().__init__(message)
        self.output = bytes(output)


class DiagShellResponseError(RuntimeError):
    def __init__(self, message, output=b""):
        super().__init__(message)
        self.output = bytes(output)


class DiagShellInterruptedError(KeyboardInterrupt):
    def __init__(self, message="DIAG shell operation interrupted", output=b""):
        super().__init__(message)
        self.output = bytes(output)


def diag_exec_shell(
    ep_out,
    ep_in,
    cmd,
    timeout=30.0,
    debug=False,
    return_bytes=False,
    progress_callback=None,
    chunk_callback=None,
):
    command = _prepare_diag_shell_command(cmd)
    pkt = diag_header(CMD_SHELL) + command + b"\x00"
    header = pkt[:4]
    ep_out.write(hdlc_encode(pkt))
    output = bytearray()
    deadline = time.monotonic() + max(0.1, float(timeout))
    rx_count = 0
    matched_count = 0
    rejected_count = 0
    end_seen = False
    final_status = None

    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            read_timeout = min(500, max(1, int(remaining * 1000)))
            try:
                raw = ep_in.read(16384, timeout=read_timeout)
            except usb.core.USBTimeoutError:
                continue

            if not raw:
                continue

            rx_count += 1
            raw = bytes(raw)
            payload = hdlc_decode(raw)
            if debug:
                _debug_diag_frame(raw, payload, rx_count, header)

            if payload is None or payload[:4] != header:
                rejected_count += 1
                continue

            matched_count += 1
            if len(payload) != SHELL_RESPONSE_PACKET_SIZE:
                rejected_count += 1
                if debug:
                    print(
                        f"[DEBUG] RX#{rx_count} invalid shell response size: "
                        f"{len(payload)}B; expected {SHELL_RESPONSE_PACKET_SIZE}B",
                        file=sys.stderr,
                    )
                continue

            status = struct.unpack_from("<i", payload, 4)[0]
            end_flag = payload[8]
            if end_flag not in (0, 1):
                rejected_count += 1
                if debug:
                    print(
                        f"[DEBUG] RX#{rx_count} invalid shell end flag: {end_flag}",
                        file=sys.stderr,
                    )
                continue

            data = payload[SHELL_RESPONSE_HEADER_SIZE:SHELL_RESPONSE_PACKET_SIZE].rstrip(b"\x00")
            if data:
                output.extend(data)
                if chunk_callback is not None:
                    chunk_callback(data)
                if progress_callback is not None:
                    progress_callback(len(output))

            final_status = status
            if debug:
                print(
                    f"[DEBUG] RX#{rx_count} shell status={status} "
                    f"end={end_flag} data={len(data)}B",
                    file=sys.stderr,
                )

            if end_flag == 1:
                end_seen = True
                break
    except KeyboardInterrupt as exc:
        raise DiagShellInterruptedError(str(exc), output) from exc

    if debug:
        print(
            f"[DEBUG] shell summary: rx={rx_count}, matched={matched_count}, "
            f"rejected={rejected_count}, output={len(output)}B, "
            f"final_status={final_status}, end={end_seen}, "
            f"timeout={not end_seen}",
            file=sys.stderr,
        )

    if not end_seen:
        raise DiagShellTimeoutError(
            f"DIAG shell did not return its final response within {timeout:g} seconds "
            f"(received {matched_count} response frames, {len(output)} output bytes)",
            output,
        )
    if final_status != 0:
        raise DiagShellResponseError(
            f"kdiag_common reported abnormal shell-child termination (status={final_status})",
            output,
        )

    result = bytes(output)
    if return_bytes:
        return result
    return result.decode("utf-8", errors="replace")


def read_factory_flag(ep_out, ep_in):
    pkt = diag_header(CMD_READ_FACTORY_MODE)
    payload = transact(ep_out, ep_in, pkt, timeout=2.0)
    if payload and len(payload) >= 10:
        status = struct.unpack_from("<H", payload, 4)[0]
        flags = struct.unpack_from("<I", payload, 6)[0]
        return status == 0, flags
    return False, 0


def write_factory_flag(ep_out, ep_in, flags, retry=3):
    flags = int(flags)
    if flags < 0 or flags > 0xFFFFFFFF:
        raise ValueError("factory flags must be an unsigned 32-bit value")
    for _ in range(max(1, int(retry))):
        pkt = diag_header(CMD_WRITE_FACTORY_MODE) + struct.pack("<I", flags)
        payload = transact(ep_out, ep_in, pkt, timeout=2.0)
        if payload and len(payload) >= 6:
            status = struct.unpack_from("<H", payload, 4)[0]
            if status == 0:
                return True
        time.sleep(0.3)
    return False


def _read_flags_with_retry(ep_out, ep_in, attempts=3, delay=0.5):
    for _ in range(attempts):
        ok, flags = read_factory_flag(ep_out, ep_in)
        if ok:
            return True, flags
        time.sleep(delay)
    return False, 0


def backup_directory():
    return Path(__file__).resolve().parent


def save_backup(flags, prefix=BACKUP_PREFIX):
    timestamp = datetime.now()
    stamp = timestamp.strftime("%Y%m%d_%H%M%S_%f")
    path = backup_directory() / f"{prefix}_{stamp}.json"
    data = {
        "timestamp": timestamp.isoformat(),
        "flags": flags,
        "flags_hex": f"0x{flags:08x}",
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def load_backup(path):
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("バックアップファイルが空です")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return int(text, 0)
    if isinstance(data, int):
        return data
    if isinstance(data, str):
        return int(data, 0)
    if isinstance(data, dict):
        if "flags" in data:
            value = data["flags"]
            return int(value) if isinstance(value, int) else int(str(value), 0)
        if "flags_hex" in data:
            return int(str(data["flags_hex"]), 0)
    raise ValueError("flags フィールドが見つかりません")


def find_latest_backup(prefix=BACKUP_PREFIX):
    directory = backup_directory()
    candidates = list(directory.glob(f"{prefix}_*.json"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def blockdev_write_path(ep_out, ep_in, path, data):
    fd = blockdev_open(ep_out, ep_in, path)
    if fd is None:
        return False
    try:
        return blockdev_write(ep_out, ep_in, fd, data)
    finally:
        blockdev_close(ep_out, ep_in, fd)


def blockdev_open(ep_out, ep_in, path, flags=O_WRONLY | O_CREAT | O_TRUNC):
    pkt = blockdev_header(SUBCMD_OPEN) + struct.pack("<IHH", flags, 0o644, 0) + path.encode() + b"\x00"
    resp = transact(ep_out, ep_in, pkt, match_len=6, timeout=3.0)
    if not resp or len(resp) < 16:
        return None
    status = struct.unpack_from("<H", resp, 6)[0]
    fd = struct.unpack_from("<I", resp, 8)[0]
    return fd if status == 0 and fd <= 4 else None


def blockdev_close(ep_out, ep_in, fd):
    pkt = blockdev_header(SUBCMD_CLOSE) + struct.pack("<I", fd)
    resp = transact(ep_out, ep_in, pkt, match_len=6, timeout=2.0)
    return resp is not None and len(resp) >= 8 and struct.unpack_from("<H", resp, 6)[0] == 0


def blockdev_write(ep_out, ep_in, fd, data):
    offset = 0
    while offset < len(data):
        chunk = data[offset:offset + 1024]
        pkt = blockdev_header(SUBCMD_WRITE) + struct.pack("<II", fd, len(chunk)) + chunk
        resp = transact(ep_out, ep_in, pkt, match_len=6, timeout=3.0)
        if not resp or len(resp) < 16:
            return False
        if struct.unpack_from("<H", resp, 6)[0] != 0:
            return False
        written = struct.unpack_from("<i", resp, 8)[0]
        if written <= 0 or written > len(chunk):
            return False
        offset += written
    return True


def diag_reboot(ep_out):
    try:
        ep_out.write(hdlc_encode(diag_header(CMD_REBOOT)))
    except (usb.core.USBError, OSError):
        pass


class DiagShell:
    def __init__(self, ep_out, ep_in, debug=False):
        self.ep_out = ep_out
        self.ep_in = ep_in
        self.debug = debug
        self.cwd = "/"
        self._interactive_session = False
        self._last_command_streamed = False
        self._transport_unsafe = False

    def _parse_cd(self, cmd):
        if cmd != "cd" and not cmd.startswith(("cd ", "cd\t")):
            return False, None, None
        try:
            parts = shlex.split(cmd, posix=True)
        except ValueError as e:
            return True, None, f"cd: {e}"
        if not parts or parts[0] != "cd":
            return False, None, None
        if len(parts) > 2:
            return True, None, "cd: too many arguments"
        return True, parts[1] if len(parts) == 2 else "/", None

    def _send_cd(self, path):
        cmd = f"cd {shlex.quote(path)}"
        output = diag_exec_shell(self.ep_out, self.ep_in, cmd, timeout=5.0, debug=self.debug)
        return output.strip("\x00\r\n")

    def _normalize(self, target, base=None):
        base = self.cwd if base is None else base
        if target.startswith("/"):
            new = target
        elif target == "..":
            new = posixpath.dirname(base.rstrip("/")) or "/"
        elif target == "." or target == "~":
            new = base
        else:
            new = posixpath.join(base, target)
        return posixpath.normpath(new)

    def _with_cwd(self, cmd):
        cwd = self.cwd if self.cwd else "/"
        return f"cd {shlex.quote(cwd)} && {cmd}"

    @staticmethod
    def _is_dmesg_snapshot(cmd):
        try:
            parts = shlex.split(cmd, posix=True)
        except ValueError:
            return False
        if not parts or parts[0] not in ("dmesg", "/system/bin/dmesg"):
            return False
        if any(part in ("|", "||", "&", "&&", ";", ">", ">>", "<", "2>", "2>&1") for part in parts):
            return False
        for part in parts[1:]:
            if part in ("-w", "--follow", "-W", "--follow-new"):
                return False
            if part.startswith("-") and not part.startswith("--") and "w" in part[1:]:
                return False
        return True

    def _dmesg_transfer_timeout(self, total_size):
        serial_port = getattr(self.ep_out, "_ser", None)
        baudrate = getattr(serial_port, "baudrate", None)
        if isinstance(baudrate, (int, float)) and baudrate > 0:
            wire_time = (total_size * 10.0) / float(baudrate)
            request_count = (total_size + SHELL_DUMP_MIN_CHUNK_SIZE - 1) // SHELL_DUMP_MIN_CHUNK_SIZE
            estimated = wire_time * 2.5 + request_count * 0.25 + 30.0
            return min(900.0, max(SHELL_DUMP_TOTAL_TIMEOUT, estimated))
        request_count = (total_size + SHELL_DUMP_MIN_CHUNK_SIZE - 1) // SHELL_DUMP_MIN_CHUNK_SIZE
        return min(900.0, max(SHELL_DUMP_TOTAL_TIMEOUT, request_count * 0.5 + 60.0))

    def _dmesg_chunk_timeout(self, chunk_size):
        serial_port = getattr(self.ep_out, "_ser", None)
        baudrate = getattr(serial_port, "baudrate", None)
        if isinstance(baudrate, (int, float)) and baudrate > 0:
            wire_time = (chunk_size * 10.0) / float(baudrate)
            return min(30.0, max(SHELL_DUMP_CHUNK_TIMEOUT, wire_time * 4.0 + 4.0))
        return SHELL_DUMP_CHUNK_TIMEOUT

    def _execute_dmesg_snapshot(self, cmd):
        remote_path = f"/data/local/tmp/.diag_shell_dmesg_{uuid.uuid4().hex}.log"
        quoted_path = shlex.quote(remote_path)
        quoted_cwd = shlex.quote(self.cwd or "/")
        marker = f"__DIAG_DMESG_{uuid.uuid4().hex}__"
        marker_prefix = ("\n" + marker + ":").encode("ascii")
        capture_command = (
            f"(cd {quoted_cwd} && {cmd}) > {quoted_path} 2>&1; "
            f"__diag_rc=$?; "
            f"set -- $(wc -c < {quoted_path} 2>/dev/null); "
            f"__diag_size=${{1:--1}}; "
            f'printf "\\n{marker}:%s:%s\\n" "$__diag_rc" "$__diag_size"; '
            f"if [ \"$__diag_size\" -lt 0 ] || [ \"$__diag_size\" -gt {SHELL_DUMP_MAX_SIZE} ]; then "
            f"rm -f {quoted_path} >/dev/null 2>&1; fi"
        )
        stream_to_console = self._interactive_session
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace") if stream_to_console else None
        collected = bytearray()
        received_total = 0
        last_display_byte = None
        transfer_started = time.monotonic()
        transfer_deadline = transfer_started + SHELL_DUMP_TOTAL_TIMEOUT
        remote_file_may_exist = False
        last_request_completed = False
        command_status = 0

        def emit_chunk(data, final=False):
            nonlocal last_display_byte
            if stream_to_console:
                if data:
                    last_display_byte = data[-1]
                text = decoder.decode(data, final=final)
                if text:
                    sys.stdout.write(text)
                    sys.stdout.flush()
            else:
                if data:
                    collected.extend(data)

        def finish_display():
            if not stream_to_console:
                return
            tail = decoder.decode(b"", final=True)
            if tail:
                sys.stdout.write(tail)
            if last_display_byte is not None and last_display_byte not in (0x0A, 0x0D):
                sys.stdout.write("\n")
            sys.stdout.flush()

        def cleanup_remote_file():
            nonlocal remote_file_may_exist, last_request_completed
            if not remote_file_may_exist or not last_request_completed:
                return False
            last_request_completed = False
            try:
                diag_exec_shell(
                    self.ep_out,
                    self.ep_in,
                    f"rm -f {quoted_path} >/dev/null 2>&1",
                    timeout=8.0,
                    debug=self.debug,
                )
                last_request_completed = True
                remote_file_may_exist = False
                return True
            except Exception:
                self._transport_unsafe = True
                return False

        print(
            "[dmesg] スナップショットを作成し、データを検証しながら転送します...",
            file=sys.stderr,
            flush=True,
        )

        try:
            remote_file_may_exist = True
            last_request_completed = False
            metadata_output = diag_exec_shell(
                self.ep_out,
                self.ep_in,
                capture_command,
                timeout=SHELL_DUMP_CAPTURE_TIMEOUT,
                debug=self.debug,
                return_bytes=True,
            )
            last_request_completed = True
            marker_pos = metadata_output.find(marker_prefix)
            if marker_pos < 0:
                raise DiagShellResponseError(
                    "dmesg metadata was not returned; check /data/local/tmp permissions and wc",
                    metadata_output,
                )

            line_start = marker_pos + len(marker_prefix)
            line_end = metadata_output.find(b"\n", line_start)
            if line_end < 0:
                raise DiagShellResponseError(
                    "dmesg metadata line was truncated",
                    metadata_output,
                )

            unexpected_prefix = metadata_output[:marker_pos].strip()
            if unexpected_prefix:
                raise DiagShellResponseError(
                    "dmesg snapshot setup failed: "
                    + unexpected_prefix.decode("utf-8", errors="replace"),
                    metadata_output,
                )

            metadata_line = metadata_output[line_start:line_end].decode(
                "ascii", errors="replace"
            ).strip()
            try:
                fields = metadata_line.split(":")
                if len(fields) != 2:
                    raise ValueError("unexpected metadata field count")
                command_status = int(fields[0], 10)
                total_size = int(fields[1], 10)
            except ValueError as exc:
                raise DiagShellResponseError(
                    f"invalid dmesg metadata: {metadata_line!r}",
                    metadata_output,
                ) from exc

            if total_size < 0 or total_size > SHELL_DUMP_MAX_SIZE:
                remote_file_may_exist = False
                raise DiagShellResponseError(
                    f"dmesg output size {total_size:,} bytes is outside the allowed range "
                    f"0..{SHELL_DUMP_MAX_SIZE:,}",
                    metadata_output,
                )

            transfer_deadline = time.monotonic() + self._dmesg_transfer_timeout(total_size)
            offset = 0
            chunk_size = SHELL_DUMP_CHUNK_SIZE
            minimum_chunk_retries = 0
            while offset < total_size:
                if time.monotonic() >= transfer_deadline:
                    raise DiagShellTimeoutError(
                        f"dmesg transfer exceeded the overall time limit at {offset:,}/{total_size:,} bytes",
                        bytes(collected),
                    )

                expected_size = min(chunk_size, total_size - offset)
                block_offset = offset // 1024
                block_count = (expected_size + 1023) // 1024
                read_command = (
                    f"dd if={quoted_path} bs=1024 skip={block_offset} "
                    f"count={block_count} 2>/dev/null"
                )
                remaining = transfer_deadline - time.monotonic()
                chunk_timeout = min(self._dmesg_chunk_timeout(expected_size), remaining)
                last_request_completed = False
                chunk_data = diag_exec_shell(
                    self.ep_out,
                    self.ep_in,
                    read_command,
                    timeout=max(0.1, chunk_timeout),
                    debug=self.debug,
                    return_bytes=True,
                )
                last_request_completed = True

                if len(chunk_data) != expected_size:
                    if chunk_size > SHELL_DUMP_MIN_CHUNK_SIZE:
                        chunk_size = max(SHELL_DUMP_MIN_CHUNK_SIZE, chunk_size // 2)
                        minimum_chunk_retries = 0
                        continue
                    if minimum_chunk_retries < SHELL_DUMP_MAX_CHUNK_RETRIES:
                        minimum_chunk_retries += 1
                        continue
                    raise DiagShellResponseError(
                        f"dmesg chunk size mismatch at offset {offset:,}: "
                        f"received {len(chunk_data):,}, expected {expected_size:,} bytes "
                        f"(minimum chunk size {SHELL_DUMP_MIN_CHUNK_SIZE:,})",
                        bytes(collected),
                    )

                minimum_chunk_retries = 0
                emit_chunk(chunk_data)
                received_total += len(chunk_data)
                offset += len(chunk_data)

            if received_total != total_size:
                raise DiagShellResponseError(
                    f"dmesg transfer size mismatch: received {received_total:,} of {total_size:,} bytes",
                    bytes(collected),
                )

            cleanup_ok = cleanup_remote_file()

            finish_display()
            if command_status != 0:
                print(
                    f"[dmesg] コマンド終了コード: {command_status}",
                    file=sys.stderr,
                    flush=True,
                )
            elapsed = max(time.monotonic() - transfer_started, 0.001)
            print(
                f"[dmesg] 取得完了: {received_total:,}/{total_size:,} bytes "
                f"({received_total / elapsed / 1024:.1f} KiB/s)",
                file=sys.stderr,
                flush=True,
            )
            if not cleanup_ok:
                print(
                    "[dmesg] 一時ファイルの削除を確認できませんでした。",
                    file=sys.stderr,
                    flush=True,
                )
            if stream_to_console:
                self._last_command_streamed = True
                return ""
            return bytes(collected).decode("utf-8", errors="replace")

        except DiagShellInterruptedError as exc:
            finish_display()
            exc.output = bytes(collected) if not stream_to_console else b""
            print(
                "[dmesg] 中断しました。通信状態を保護するため追加コマンドは送信しません。",
                file=sys.stderr,
                flush=True,
            )
            raise
        except KeyboardInterrupt as exc:
            finish_display()
            print(
                "[dmesg] 中断しました。通信状態を保護するため追加コマンドは送信しません。",
                file=sys.stderr,
                flush=True,
            )
            raise DiagShellInterruptedError(str(exc), bytes(collected)) from exc
        except (DiagShellTimeoutError, DiagShellResponseError) as exc:
            if last_request_completed:
                cleanup_remote_file()
            finish_display()
            exc.output = bytes(collected) if not stream_to_console else b""
            raise

    def execute(self, raw_cmd):
        self._last_command_streamed = False
        cmd = raw_cmd.strip()
        if not cmd:
            return ""

        is_cd, target, parse_error = self._parse_cd(cmd)
        if is_cd:
            if parse_error:
                return parse_error
            new_path = self._normalize(target)
            err = self._send_cd(new_path)
            if err:
                return err
            self.cwd = new_path
            return ""

        if cmd == "pwd":
            return self.cwd

        if self._is_dmesg_snapshot(cmd):
            return self._execute_dmesg_snapshot(cmd)

        wrapped = self._with_cwd(cmd)
        return diag_exec_shell(self.ep_out, self.ep_in, wrapped, timeout=SHELL_COMMAND_TIMEOUT, debug=self.debug)

    def run_script(self, script_content):
        if not script_content.strip():
            return ""
        combined = f"cd {shlex.quote(self.cwd or '/')} && {{\n{script_content}\n}}"
        return diag_exec_shell(
            self.ep_out,
            self.ep_in,
            combined,
            timeout=SHELL_COMMAND_TIMEOUT,
            debug=self.debug,
        )

    def interactive(self):
        self._interactive_session = True
        print("\n[DIAG シェル]")
        print(f"  現在のディレクトリ: {self.cwd}")
        print("  終了: Ctrl+C または 'exit'")
        print()
        while True:
            try:
                cmd = input(f"diag:{self.cwd}# ").strip()
            except EOFError:
                break
            except KeyboardInterrupt:
                print("\n中断されました。")
                break

            if not cmd:
                continue
            if cmd.lower() in ("exit", "quit"):
                break

            source_parts = cmd.split(None, 1)
            if len(source_parts) == 2 and source_parts[0] in ("source", "."):
                fname = source_parts[1].strip()
                if len(fname) >= 2 and fname[0] == fname[-1] and fname[0] in ("'", '"'):
                    fname = fname[1:-1]
                try:
                    with open(fname, "r", encoding="utf-8") as f:
                        content = f.read()
                    print(f"[実行] {fname} のスクリプトを実行中...")
                    out = self.run_script(content)
                    if out:
                        write_shell_output(out)
                    else:
                        print("(スクリプト実行完了 - 出力なし)")
                except FileNotFoundError:
                    print(f"ファイル '{fname}' が見つかりません。")
                except DiagShellInterruptedError as e:
                    if e.output:
                        write_shell_output(e.output)
                    print("\n[中断] 実行中の処理を中断しました。DIAGシェルを終了します。")
                    break
                except KeyboardInterrupt:
                    print("\n[中断] 実行中の処理を中断しました。DIAGシェルを終了します。")
                    break
                except DiagShellTimeoutError as e:
                    if e.output:
                        write_shell_output(e.output)
                    print(f"[!] DIAG応答タイムアウト: {e}")
                    print("[!] 応答が未完了のため通信を再利用せず、シェルを終了します。")
                    break
                except DiagShellResponseError as e:
                    if e.output:
                        write_shell_output(e.output)
                    print(f"[!] DIAG実行側エラー: {e}")
                    if self._transport_unsafe:
                        print("[!] DIAG通信状態を確認できないため、シェルを終了します。")
                        break
                except usb.core.USBError as e:
                    print(f"[!] USBエラー: {e}")
                    break
                continue

            try:
                is_cd, _, _ = self._parse_cd(cmd)
                out = self.execute(cmd)
                if out:
                    write_shell_output(out)
                elif not is_cd and not self._last_command_streamed:
                    print("(実行完了 - 出力なし)")
                if self._transport_unsafe:
                    print("[!] DIAG通信状態を確認できないため、シェルを終了します。")
                    break
            except DiagShellInterruptedError as e:
                if e.output:
                    write_shell_output(e.output)
                print("\n[中断] 実行中の処理を中断しました。DIAGシェルを終了します。")
                break
            except KeyboardInterrupt:
                print("\n[中断] 実行中の処理を中断しました。DIAGシェルを終了します。")
                break
            except DiagShellTimeoutError as e:
                if e.output:
                    write_shell_output(e.output)
                print(f"[!] DIAG応答タイムアウト: {e}")
                print("[!] 応答が未完了のため通信を再利用せず、シェルを終了します。")
                break
            except DiagShellResponseError as e:
                if e.output:
                    write_shell_output(e.output)
                print(f"[!] DIAG実行側エラー: {e}")
                if self._transport_unsafe:
                    print("[!] DIAG通信状態を確認できないため、シェルを終了します。")
                    break
            except usb.core.USBError as e:
                print(f"[!] USBエラー: {e}")
                break
            except Exception as e:
                print(f"[!] エラー: {e}")
                break
        self._interactive_session = False


def _report_backup(ok, flags, prefix):
    if not ok:
        print("[警告] 現在のフラグを読み取れませんでした。バックアップは作成されません。")
        return
    if flags == FACTORY_PERMISSIVE:
        print(f"[情報] 現在のフラグは 0x{flags:08x} のためバックアップをスキップします。")
        return
    path = save_backup(flags, prefix=prefix)
    print(f"[バックアップ] {path} に 0x{flags:08x} を保存しました。")


def _run_restore(transport, args):
    restore_path = Path(args.file) if args.file else find_latest_backup()
    if restore_path is None or not Path(restore_path).is_file():
        print(f"エラー: バックアップファイルが見つかりません: {restore_path}")
        return

    ok, current_flags = _read_flags_with_retry(transport.ep_out, transport.ep_in)
    _report_backup(ok, current_flags, RESTORE_SAFETY_PREFIX)

    try:
        restore_flags = load_backup(restore_path)
    except Exception as e:
        print(f"エラー: バックアップ読み込み失敗: {e}")
        return

    print(f"\n[復元] {restore_path} から 0x{restore_flags:08x} を書き込み中...")
    if write_factory_flag(transport.ep_out, transport.ep_in, restore_flags):
        print("  [OK] 復元完了")
    else:
        print("  [エラー] 復元失敗")

    ok, after = read_factory_flag(transport.ep_out, transport.ep_in)
    if ok:
        print(f"  現在のフラグ: 0x{after:08x} (kcpermissive: {bool(after & FACTORY_PERMISSIVE)})")


def _run_normal(transport, args):
    ok, original_flags = _read_flags_with_retry(transport.ep_out, transport.ep_in)
    _report_backup(ok, original_flags, BACKUP_PREFIX)

    print("\n[準備] kcpermissive (0x04) を書き込み中...")
    if write_factory_flag(transport.ep_out, transport.ep_in, FACTORY_PERMISSIVE):
        print("  [OK] 書き込み完了")
    else:
        print("  [警告] 書き込み失敗 (後で試せます)")
    ok, flags = read_factory_flag(transport.ep_out, transport.ep_in)
    if ok:
        print(f"  現在のフラグ: 0x{flags:08x} (kcpermissive: {bool(flags & FACTORY_PERMISSIVE)})")
    if args.shell:
        shell = DiagShell(transport.ep_out, transport.ep_in, debug=args.debug)
        shell.interactive()
    else:
        print("\nシェルを開くには --shell オプションを付けて再実行してください。")


def main():
    parser = argparse.ArgumentParser(description="Kyocera DIAG シェル ")
    parser.add_argument("--shell", action="store_true", help="インタラクティブシェルを開く")
    parser.add_argument("--port", help="DIAGシリアルポート (例: COM18)。Windowsでは通常こちらを使用")
    parser.add_argument("--baud", type=int, default=115200, help="シリアル通信速度 (既定: 115200)")
    parser.add_argument("--usb", action="store_true", help="libusb経由を強制する")
    parser.add_argument("--debug", action="store_true", help="DIAG受信フレームとシェル応答の解析情報を表示する")
    parser.add_argument("--restore", action="store_true", help="バックアップから値を復元する")
    parser.add_argument("--file", help="復元元のバックアップファイル (省略時は最新のバックアップ)")
    args = parser.parse_args()
    if args.baud <= 0:
        parser.error("--baud must be greater than zero")

    print("=== Kyocera DIAG シェル ===")

    try:
        transport = open_transport(args)
    except (usb.core.USBError, RuntimeError, OSError, ImportError) as e:
        print(f"エラー: デバイスを開けませんでした: {e}")
        print("Windows では --port COMxx を指定するか、Zadig で WinUSB ドライバを割り当ててください。")
        print("Linux では udev ルールや sudo 実行を確認してください。")
        if not USB_AVAILABLE and not args.port:
            print("USB接続には pyusb と libusb が必要です。シリアル接続には pyserial が必要です。")
        if args.port:
            print("シリアル接続には pyserial が必要です。")
        sys.exit(1)

    if transport is None:
        print("エラー: デバイスが見つかりません。")
        print("Windows では Qualcomm HS-USB Diagnostics の COM ポートを --port COMxx で指定できます。")
        print("Linux では lsusb で VID:PID を確認してください (対応一覧は USB_IDS を参照)。")
        sys.exit(1)

    print(f"デバイス: {transport.label} [{transport.detail}]")

    try:
        if args.restore:
            _run_restore(transport, args)
        else:
            _run_normal(transport, args)
    finally:
        transport.close()

    print("\n終了しました。")


if __name__ == "__main__":
    main()
