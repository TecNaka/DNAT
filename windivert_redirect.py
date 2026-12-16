#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
windivert_redirect.py
=====================

1-to-1 destination NAT (DNAT) IPv4 dengan dua backend:

  * Windows  : pydivert / WinDivert (rewriting paket di userspace).
  * WSL/Linux: netfilter iptables NAT + conntrack (di kernel Linux).

Program ini membelokkan semua paket IPv4 outbound yang menuju ``--from-ip``
ke ``--to-ip``, lalu mengembalikan alamat sumber balasan dari ``--to-ip``
menjadi ``--from-ip`` agar aplikasi/OS pengirim tetap melihat balasan dari
alamat yang memang ia hubungi.

Cakupan:
  * IPv4 (ICMP, TCP, UDP, dan protokol IP lain).
  * Checksum IPv4/TCP/UDP/ICMP dihitung ulang (pydivert di Windows, kernel
    netfilter di Linux).
  * Flow tracking: di Windows memakai tabel flow; di Linux conntrack kernel
    otomatis memulihkan balasan hanya untuk flow yang di-DNAT.
  * Logging trafik, pengecekan Administrator/root, dan shutdown bersih Ctrl+C.

Catatan penting:
  * WinDivert adalah driver kernel Windows dan TIDAK bisa dijalankan di WSL.
    Karena itu di WSL/Linux program memakai iptables di kernel Linux; hasil
    akhirnya sama. Di WSL, aturan ini tidak menyentuh Windows.
  * Di WSL, aturan hanya berlaku untuk proses/trafik di dalam WSL, bukan
    aplikasi Windows.
  * Windows: jalankan sebagai Administrator.
  * WSL/Linux: jalankan dengan sudo (root).

Contoh:
    Windows   : python windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
    WSL/Linux : sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
"""

from __future__ import annotations

import argparse
import ctypes
import ipaddress
import logging
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

__version__ = "2.0.0"

LOGGER = logging.getLogger("windivert-redirect")

# Nomor protokol IP.
PROTO_ICMP = 1
PROTO_TCP = 6
PROTO_UDP = 17

# Tipe ICMP echo.
ICMP_ECHO_REPLY = 0
ICMP_ECHO_REQUEST = 8

# Umur flow. Flow TCP yang masih terbuka dipertahankan lama supaya koneksi
# idle tidak putus; flow yang sudah FIN/RST dibersihkan lebih cepat.
TCP_FLOW_TTL = 24 * 60 * 60.0       # 24 jam
UDP_FLOW_TTL = 5 * 60.0             # 5 menit
ICMP_FLOW_TTL = 2 * 60.0            # 2 menit
OTHER_FLOW_TTL = 10 * 60.0          # 10 menit
TCP_CLOSE_GRACE = 2 * 60.0          # 2 menit setelah FIN
PRUNE_INTERVAL = 5.0                # detik

PROTOCOL_NAMES = {
    1: "ICMP",
    2: "IGMP",
    6: "TCP",
    17: "UDP",
    41: "IPv6",
    47: "GRE",
    50: "ESP",
    51: "AH",
    58: "ICMPv6",
    89: "OSPF",
}

# Nama chain iptables milik program (dibuat sendiri agar tidak mengganggu
# aturan lain yang sudah ada di WSL).
IPT_CHAIN_OUT = "WDNAT_OUT"
IPT_CHAIN_PRE = "WDNAT_PRE"

IPTABLES_LOCK_PATH = "/run/windivert_redirect.lock"

# Logging flow Linux: conntrack adalah sumber yang andal (LOG target kernel
# tidak selalu menghasilkan output di kernel WSL).
CONNTRACK_PATH = "/proc/net/nf_conntrack"
CONNTRACK_POLL_INTERVAL = 1.0
CONNTRACK_FLOW_TTL = 30 * 60.0


@dataclass(frozen=True)
class FlowKey:
    """Kunci flow 5-tuple yang disederhanakan."""

    proto: int
    local_ip: str
    local_port: int
    remote_ip: str
    remote_port: int


@dataclass
class FlowEntry:
    """State satu flow yang pernah di-redirect."""

    created: float
    last_seen: float
    ttl: float
    expires_at: Optional[float] = None
    packets_out: int = 0
    packets_in: int = 0

    def expired(self, now: float) -> bool:
        if self.expires_at is not None:
            return now >= self.expires_at
        return (now - self.last_seen) > self.ttl


class FlowTable:
    """Tabel flow yang dipakai untuk memetakan balasan inbound."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._flows: Dict[FlowKey, FlowEntry] = {}
        self._last_prune = clock()

    def __len__(self) -> int:
        return len(self._flows)

    def record(self, key: FlowKey, ttl: float, reset: bool = False) -> FlowEntry:
        now = self._clock()
        entry = self._flows.get(key)

        if entry is None or reset:
            entry = FlowEntry(created=now, last_seen=now, ttl=ttl)
            self._flows[key] = entry
        else:
            entry.last_seen = now
            if entry.expires_at is None:
                entry.ttl = ttl

        entry.packets_out += 1
        return entry

    def match(self, keys: Iterable[FlowKey]) -> Optional[FlowKey]:
        now = self._clock()
        for key in keys:
            entry = self._flows.get(key)
            if entry is None:
                continue
            if entry.expired(now):
                self._flows.pop(key, None)
                continue
            entry.last_seen = now
            entry.packets_in += 1
            return key
        return None

    def mark_closing(self, keys: Iterable[FlowKey], grace: float = TCP_CLOSE_GRACE) -> None:
        now = self._clock()
        for key in keys:
            entry = self._flows.get(key)
            if entry is not None:
                entry.expires_at = now + grace

    def remove(self, keys: Iterable[FlowKey]) -> None:
        for key in keys:
            self._flows.pop(key, None)

    def prune(self, force: bool = False) -> None:
        now = self._clock()
        if not force and (now - self._last_prune) < PRUNE_INTERVAL:
            return

        self._last_prune = now
        expired = [key for key, entry in self._flows.items() if entry.expired(now)]
        for key in expired:
            del self._flows[key]


# ---------------------------------------------------------------------------
# Helper packet / flow
# ---------------------------------------------------------------------------


def _safe_attr(obj: Any, name: str) -> Any:
    """Ambil atribut paket tanpa membuat error parsing mematikan program."""
    try:
        return getattr(obj, name)
    except Exception:
        return None


def _packet_protocol(packet: Any) -> Optional[int]:
    """Kembalikan nomor protokol IP (1/6/17/...) atau None."""
    try:
        protocol = packet.protocol
    except Exception:
        return None

    # pydivert mengembalikan tuple (protocol, offset).
    if isinstance(protocol, (tuple, list)):
        protocol = protocol[0] if protocol else None

    if protocol is None:
        return None

    try:
        return int(protocol)
    except (TypeError, ValueError):
        return None


def _ipv4_fragment_flags(packet: Any) -> Tuple[bool, bool]:
    """Kembalikan (non_first_fragment, more_fragments)."""
    ipv4 = _safe_attr(packet, "ipv4")
    if ipv4 is None:
        return False, False

    try:
        frag_offset = int(ipv4.frag_offset)
        more_fragments = bool(ipv4.mf)
    except Exception:
        return False, False

    return frag_offset != 0, more_fragments


def _icmp_info(packet: Any) -> Tuple[Optional[int], Optional[int], Optional[Tuple[int, int]]]:
    """Kembalikan (type, code, (id, sequence)) untuk ICMP echo."""
    icmp = _safe_attr(packet, "icmp")
    if icmp is None:
        return None, None, None

    icmp_type = _safe_attr(icmp, "type")
    icmp_code = _safe_attr(icmp, "code")
    try:
        icmp_type = int(icmp_type) if icmp_type is not None else None
        icmp_code = int(icmp_code) if icmp_code is not None else None
    except (TypeError, ValueError):
        icmp_type = None
        icmp_code = None

    echo: Optional[Tuple[int, int]] = None
    try:
        raw = icmp.raw
        # Header ICMP echo: type(1) code(1) checksum(2) id(2) sequence(2)
        if len(raw) >= 8:
            ident, sequence = struct.unpack_from("!HH", raw, 4)
            echo = (int(ident), int(sequence))
    except Exception:
        echo = None

    return icmp_type, icmp_code, echo


def _tcp_flags(packet: Any) -> Tuple[bool, bool, bool]:
    """Kembalikan (syn, rst, fin)."""
    # Fragmen non-pertama tidak membawa header TCP; jangan parsing payload
    # sebagai header TCP.
    non_first_fragment, _more_fragments = _ipv4_fragment_flags(packet)
    if non_first_fragment:
        return False, False, False

    tcp = _safe_attr(packet, "tcp")
    if tcp is None:
        return False, False, False

    try:
        return bool(tcp.syn), bool(tcp.rst), bool(tcp.fin)
    except Exception:
        return False, False, False


def _dedupe_keys(keys: List[FlowKey]) -> List[FlowKey]:
    seen: Set[FlowKey] = set()
    result: List[FlowKey] = []
    for key in keys:
        if key not in seen:
            seen.add(key)
            result.append(key)
    return result


def outbound_flow_keys(packet: Any, from_ip: str) -> List[FlowKey]:
    """Bangun kunci flow untuk paket outbound menuju ``from_ip``."""
    proto = _packet_protocol(packet)
    src_ip = _safe_attr(packet, "src_addr")
    if proto is None or not src_ip:
        return []

    non_first_fragment, more_fragments = _ipv4_fragment_flags(packet)
    keys: List[FlowKey] = []

    if proto in (PROTO_TCP, PROTO_UDP) and not non_first_fragment:
        src_port = _safe_attr(packet, "src_port")
        dst_port = _safe_attr(packet, "dst_port")
        if src_port is not None and dst_port is not None:
            keys.append(
                FlowKey(
                    proto=proto,
                    local_ip=str(src_ip),
                    local_port=int(src_port),
                    remote_ip=from_ip,
                    remote_port=int(dst_port),
                )
            )
    elif proto == PROTO_ICMP and not non_first_fragment:
        icmp_type, _icmp_code, echo = _icmp_info(packet)
        if icmp_type == ICMP_ECHO_REQUEST and echo is not None:
            ident, sequence = echo
            keys.append(
                FlowKey(
                    proto=proto,
                    local_ip=str(src_ip),
                    local_port=int(ident),
                    remote_ip=from_ip,
                    remote_port=int(sequence),
                )
            )

    # Untuk fragmen dan protokol tanpa port, gunakan kunci generik.
    if not keys or non_first_fragment or more_fragments:
        keys.append(
            FlowKey(
                proto=proto,
                local_ip=str(src_ip),
                local_port=0,
                remote_ip=from_ip,
                remote_port=0,
            )
        )

    return _dedupe_keys(keys)


def inbound_flow_keys(packet: Any, from_ip: str) -> List[FlowKey]:
    """Bangun kunci flow untuk paket inbound dari ``to_ip``."""
    proto = _packet_protocol(packet)
    dst_ip = _safe_attr(packet, "dst_addr")
    if proto is None or not dst_ip:
        return []

    non_first_fragment, more_fragments = _ipv4_fragment_flags(packet)
    keys: List[FlowKey] = []

    if proto in (PROTO_TCP, PROTO_UDP) and not non_first_fragment:
        src_port = _safe_attr(packet, "src_port")
        dst_port = _safe_attr(packet, "dst_port")
        if src_port is not None and dst_port is not None:
            # Di paket balasan: source = port remote, destination = port lokal.
            keys.append(
                FlowKey(
                    proto=proto,
                    local_ip=str(dst_ip),
                    local_port=int(dst_port),
                    remote_ip=from_ip,
                    remote_port=int(src_port),
                )
            )
    elif proto == PROTO_ICMP and not non_first_fragment:
        icmp_type, _icmp_code, echo = _icmp_info(packet)
        if icmp_type == ICMP_ECHO_REPLY and echo is not None:
            ident, sequence = echo
            keys.append(
                FlowKey(
                    proto=proto,
                    local_ip=str(dst_ip),
                    local_port=int(ident),
                    remote_ip=from_ip,
                    remote_port=int(sequence),
                )
            )

    if not keys or non_first_fragment or more_fragments:
        keys.append(
            FlowKey(
                proto=proto,
                local_ip=str(dst_ip),
                local_port=0,
                remote_ip=from_ip,
                remote_port=0,
            )
        )

    return _dedupe_keys(keys)


def _flow_ttl(proto: Optional[int]) -> float:
    if proto == PROTO_TCP:
        return TCP_FLOW_TTL
    if proto == PROTO_UDP:
        return UDP_FLOW_TTL
    if proto == PROTO_ICMP:
        return ICMP_FLOW_TTL
    return OTHER_FLOW_TTL


def _proto_name(proto: Optional[int]) -> str:
    if proto is None:
        return "IP"
    return PROTOCOL_NAMES.get(proto, "PROTO-{}".format(proto))


def _format_packet(packet: Any) -> str:
    """Format ringkas untuk log: protokol, IP asal, IP tujuan."""
    proto = _packet_protocol(packet)
    name = _proto_name(proto)

    src = _safe_attr(packet, "src_addr") or "?"
    dst = _safe_attr(packet, "dst_addr") or "?"
    src_port = _safe_attr(packet, "src_port")
    dst_port = _safe_attr(packet, "dst_port")

    if src_port is not None:
        src = "{}:{}".format(src, src_port)
    if dst_port is not None:
        dst = "{}:{}".format(dst, dst_port)

    detail = ""
    if proto == PROTO_ICMP:
        icmp_type, icmp_code, _echo = _icmp_info(packet)
        if icmp_type is not None:
            detail = " type={}".format(icmp_type)
            if icmp_code is not None:
                detail += "/{}".format(icmp_code)

    return "{} {} -> {}".format(name + detail, src, dst)


# ---------------------------------------------------------------------------
# Redirector
# ---------------------------------------------------------------------------


class Redirector:
    """Worker thread yang menjalankan handle WinDivert."""

    def __init__(
        self,
        win_divert_factory: Any,
        from_ip: str,
        to_ip: str,
        all_inbound: bool = False,
        packet_log_level: int = logging.INFO,
    ) -> None:
        self._win_divert_factory = win_divert_factory
        self.from_ip = from_ip
        self.to_ip = to_ip
        self.all_inbound = all_inbound
        self.packet_log_level = packet_log_level

        self.filter_expr = (
            "(outbound and ip.DstAddr == {from_ip}) or "
            "(inbound and ip.SrcAddr == {to_ip})"
        ).format(from_ip=from_ip, to_ip=to_ip)

        self._flows = FlowTable()
        self._stop_event = threading.Event()
        self._handle_lock = threading.Lock()
        self._handle: Optional[Any] = None
        self._thread: Optional[threading.Thread] = None
        self._error: Optional[BaseException] = None

        self.out_redirected = 0
        self.in_restored = 0
        self.in_unmatched = 0
        self.send_errors = 0
        self.recv_errors = 0
        self.process_errors = 0

    @property
    def error(self) -> Optional[BaseException]:
        return self._error

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Redirector sudah dimulai.")
        self._thread = threading.Thread(
            target=self._run,
            name="windivert-redirector",
            daemon=True,
        )
        self._thread.start()

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def shutdown(self) -> None:
        """Minta worker berhenti dan tutup handle untuk membangunkan recv()."""
        self._stop_event.set()
        self._close_handle()

    def summary(self) -> str:
        return (
            "outbound_redirected={} inbound_restored={} inbound_unmatched={} "
            "active_flows={} send_errors={} recv_errors={} process_errors={}"
        ).format(
            self.out_redirected,
            self.in_restored,
            self.in_unmatched,
            len(self._flows),
            self.send_errors,
            self.recv_errors,
            self.process_errors,
        )

    # -- internal ---------------------------------------------------------

    def _run(self) -> None:
        handle = None
        try:
            handle = self._win_divert_factory(self.filter_expr)
            handle.open()

            with self._handle_lock:
                if self._stop_event.is_set():
                    close_immediately = True
                else:
                    self._handle = handle
                    close_immediately = False

            if close_immediately:
                self._safe_close(handle)
                return

            LOGGER.info("Handle WinDivert terbuka.")

            while not self._stop_event.is_set():
                try:
                    packet = handle.recv()
                except BaseException as exc:
                    if self._stop_event.is_set():
                        break
                    self.recv_errors += 1
                    raise

                if packet is None:
                    continue

                self._handle_packet(handle, packet)
                self._flows.prune()
        except BaseException as exc:
            if not self._stop_event.is_set():
                self._error = exc
                LOGGER.exception("Loop WinDivert gagal: %s", exc)
            else:
                LOGGER.debug("Loop WinDivert berhenti: %s", exc)
        finally:
            self._stop_event.set()
            self._close_handle()
            LOGGER.debug("Thread WinDivert berhenti.")

    def _close_handle(self) -> None:
        with self._handle_lock:
            handle = self._handle
            self._handle = None

        if handle is not None:
            self._safe_close(handle)

    @staticmethod
    def _safe_close(handle: Any) -> None:
        try:
            if getattr(handle, "is_open", True):
                handle.close()
                LOGGER.debug("Handle WinDivert ditutup.")
        except Exception as exc:
            LOGGER.debug("Gagal menutup handle WinDivert: %s", exc)

    def _handle_packet(self, handle: Any, packet: Any) -> None:
        try:
            if bool(_safe_attr(packet, "is_outbound")):
                self._handle_outbound(handle, packet)
            elif bool(_safe_attr(packet, "is_inbound")):
                self._handle_inbound(handle, packet)
            else:
                self._send(handle, packet)
        except Exception:
            self.process_errors += 1
            LOGGER.exception("Gagal memproses paket; paket di-drop")

    def _handle_outbound(self, handle: Any, packet: Any) -> None:
        dst_addr = _safe_attr(packet, "dst_addr")
        if dst_addr != self.from_ip:
            # Filter seharusnya sudah membatasi, ini hanya pengaman.
            self._send(handle, packet)
            return

        proto = _packet_protocol(packet)
        keys = outbound_flow_keys(packet, self.from_ip)
        syn, rst, fin = _tcp_flags(packet)

        if rst:
            # Koneksi direset: jangan pertahankan flow lama.
            self._flows.remove(keys)
        else:
            ttl = _flow_ttl(proto)
            for key in keys:
                self._flows.record(key, ttl, reset=syn)
            if fin:
                self._flows.mark_closing(keys)

        before = _format_packet(packet)
        packet.dst_addr = self.to_ip
        if not self._send(handle, packet):
            return

        self.out_redirected += 1
        LOGGER.log(
            self.packet_log_level,
            "OUT %s | redirect-dst=%s",
            before,
            self.to_ip,
        )

    def _handle_inbound(self, handle: Any, packet: Any) -> None:
        src_addr = _safe_attr(packet, "src_addr")
        if src_addr != self.to_ip:
            # Filter seharusnya sudah membatasi, ini hanya pengaman.
            self._send(handle, packet)
            return

        keys = inbound_flow_keys(packet, self.from_ip)
        matched = self.all_inbound or (self._flows.match(keys) is not None)

        if not matched:
            self.in_unmatched += 1
            before = _format_packet(packet)
            if self._send(handle, packet):
                LOGGER.log(
                    self.packet_log_level,
                    "IN  %s | no-flow passthrough",
                    before,
                )
            return

        _syn, rst, fin = _tcp_flags(packet)
        if rst:
            self._flows.remove(keys)
        elif fin:
            self._flows.mark_closing(keys)

        before = _format_packet(packet)
        packet.src_addr = self.from_ip
        if not self._send(handle, packet):
            return

        self.in_restored += 1
        LOGGER.log(
            self.packet_log_level,
            "IN  %s | restore-src=%s",
            before,
            self.from_ip,
        )

    def _send(self, handle: Any, packet: Any) -> bool:
        if self._stop_event.is_set():
            return False

        # pydivert.send() sebenarnya sudah menghitung ulang checksum, tetapi
        # panggilan eksplisit ini membuat perilaku jelas dan tidak bergantung
        # pada default versi pydivert.
        try:
            recalculate = getattr(packet, "recalculate_checksums", None)
            if callable(recalculate):
                recalculate()
        except Exception:
            self.send_errors += 1
            LOGGER.exception("Gagal menghitung ulang checksum; paket di-drop")
            return False

        try:
            handle.send(packet)
            return True
        except Exception as exc:
            if self._stop_event.is_set():
                return False
            self.send_errors += 1
            LOGGER.warning("Gagal mengirim paket: %s", exc)
            return False


# ---------------------------------------------------------------------------
# Backend Linux / WSL: iptables NAT + conntrack
# ---------------------------------------------------------------------------


class LinuxNatError(RuntimeError):
    """Kesalahan saat menyiapkan atau membersihkan NAT di WSL/Linux."""


def _iptables_candidates() -> List[str]:
    names = [
        "iptables",
        "iptables-legacy",
        "iptables-nft",
        "/usr/sbin/iptables",
        "/sbin/iptables",
        "/usr/sbin/iptables-legacy",
        "/usr/sbin/iptables-nft",
        "/sbin/iptables-legacy",
        "/sbin/iptables-nft",
    ]
    found: List[str] = []
    for name in names:
        path = shutil.which(name)
        if path and path not in found:
            found.append(path)
    return found


class Iptables:
    """Pembungkus pemanggilan binary iptables yang terdeteksi."""

    def __init__(self, binary: str) -> None:
        self.binary = binary

    @classmethod
    def detect(cls) -> "Iptables":
        errors: List[str] = []

        for path in _iptables_candidates():
            try:
                proc = subprocess.run(
                    [path, "-t", "nat", "-L", "-n"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=10,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                errors.append("{}: {}".format(path, exc))
                continue

            if proc.returncode == 0:
                LOGGER.debug("Memakai iptables: %s", path)
                return cls(path)

            detail = (proc.stderr or proc.stdout).strip().replace("\n", " ")
            errors.append("{}: {}".format(path, detail))

        raise LinuxNatError(
            "Tidak ada iptables dengan dukungan NAT yang dapat dipakai. "
            "Pastikan paket iptables terpasang dan kernel Linux mendukung "
            "netfilter NAT (CONFIG_IP_NF_NAT).\n" + "\n".join(errors)
        )

    def run(
        self, table: str, args: Sequence[str], check: bool = True
    ) -> "subprocess.CompletedProcess[str]":
        # -w 5: tunggu xtables lock (hindari gagal saat ada proses iptables lain,
        # misalnya tool monitoring atau instance setup lain yang singkat).
        command = [self.binary, "-w", "5", "-t", table] + list(args)
        LOGGER.debug("iptables: %s", " ".join(command))

        try:
            proc = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as exc:
            raise LinuxNatError(
                "Gagal menjalankan {}: {}".format(self.binary, exc)
            )

        if check and proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise LinuxNatError(
                "Perintah iptables gagal: {}\n{}".format(
                    " ".join(command), detail
                )
            )
        return proc


@dataclass(frozen=True)
class ConntrackFlow:
    """Satu flow DNAT yang terlihat di /proc/net/nf_conntrack."""

    key: Tuple[Any, ...]
    proto: str
    src: str
    sport: Optional[str]
    dport: Optional[str]
    reply_packets: int
    detail: str


def _conntrack_fields(tokens: Sequence[str]) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            fields.setdefault(key, value)
    return fields


def _endpoint(ip: str, port: Optional[str]) -> str:
    return "{}:{}".format(ip, port) if port else ip


def parse_conntrack_line(
    line: str, from_ip: str, to_ip: str
) -> Optional[ConntrackFlow]:
    """Kembalikan flow DNAT FROM->TO dari satu baris nf_conntrack."""
    tokens = line.split()
    if len(tokens) < 8 or tokens[0] != "ipv4" or not tokens[3].isdigit():
        return None

    proto_num = int(tokens[3])
    proto = PROTOCOL_NAMES.get(proto_num, tokens[2].upper())

    src_positions = [
        index for index, token in enumerate(tokens) if token.startswith("src=")
    ]
    if len(src_positions) < 2:
        return None

    orig = _conntrack_fields(tokens[src_positions[0]:src_positions[1]])
    reply = _conntrack_fields(tokens[src_positions[1]:])

    if orig.get("src") is None or orig.get("dst") != from_ip:
        return None
    if reply.get("src") != to_ip:
        return None

    sport = orig.get("sport")
    dport = orig.get("dport")

    detail = ""
    if "type" in orig:
        detail = " type={}".format(orig["type"])
        if "code" in orig:
            detail += "/{}".format(orig["code"])

    try:
        reply_packets = int(reply.get("packets", "0"))
    except ValueError:
        reply_packets = 0

    key = (
        proto_num,
        orig.get("src", ""),
        sport or "",
        orig.get("dst", ""),
        dport or "",
        orig.get("id", ""),
        orig.get("type", ""),
    )

    return ConntrackFlow(
        key=key,
        proto=proto,
        src=orig.get("src", "?"),
        sport=sport,
        dport=dport,
        reply_packets=reply_packets,
        detail=detail,
    )


class ConntrackFlowLogger(threading.Thread):
    """Log flow DNAT dengan memantau /proc/net/nf_conntrack (root)."""

    def __init__(
        self,
        stop_event: threading.Event,
        from_ip: str,
        to_ip: str,
        log_level: int,
    ) -> None:
        super().__init__(name="conntrack-flow-log", daemon=True)
        self._stop_event = stop_event
        self.from_ip = from_ip
        self.to_ip = to_ip
        self.log_level = log_level

        self.available: Optional[bool] = None
        self.out_flows = 0
        self.in_flows = 0

        self._out_logged: Set[Tuple[Any, ...]] = set()
        self._in_logged: Set[Tuple[Any, ...]] = set()
        self._last_seen: Dict[Tuple[Any, ...], float] = {}

    def run(self) -> None:
        try:
            initial = self._read_lines()
        except OSError as exc:
            self.available = False
            LOGGER.info(
                "Log flow via conntrack tidak tersedia (%s). Paket tetap "
                "di-DNAT; ringkasan statistik tetap dicatat.",
                exc,
            )
            return

        self.available = True
        now = time.monotonic()

        # Baseline: jangan log flow yang sudah ada sebelum program berjalan.
        for line in initial:
            flow = parse_conntrack_line(line, self.from_ip, self.to_ip)
            if flow is not None:
                self._out_logged.add(flow.key)
                self._in_logged.add(flow.key)
                self._last_seen[flow.key] = now

        while not self._stop_event.is_set():
            try:
                lines = self._read_lines()
            except OSError as exc:
                LOGGER.debug("Gagal membaca %s: %s", CONNTRACK_PATH, exc)
            else:
                self._process(lines)
            if self._stop_event.wait(CONNTRACK_POLL_INTERVAL):
                break

    @staticmethod
    def _read_lines() -> List[str]:
        with open(CONNTRACK_PATH, "r", encoding="utf-8", errors="replace") as handle:
            return handle.readlines()

    def _process(self, lines: Iterable[str]) -> None:
        now = time.monotonic()

        for line in lines:
            flow = parse_conntrack_line(line, self.from_ip, self.to_ip)
            if flow is None:
                continue

            self._last_seen[flow.key] = now

            if flow.key not in self._out_logged:
                self._out_logged.add(flow.key)
                self.out_flows += 1
                LOGGER.log(
                    self.log_level,
                    "OUT %s%s %s -> %s | redirect-dst=%s",
                    flow.proto,
                    flow.detail,
                    _endpoint(flow.src, flow.sport),
                    _endpoint(self.from_ip, flow.dport),
                    self.to_ip,
                )

            if flow.reply_packets > 0 and flow.key not in self._in_logged:
                self._in_logged.add(flow.key)
                self.in_flows += 1
                LOGGER.log(
                    self.log_level,
                    "IN  %s %s -> %s | restore-src=%s",
                    flow.proto,
                    _endpoint(self.to_ip, flow.dport),
                    _endpoint(flow.src, flow.sport),
                    self.from_ip,
                )

        self._prune(now)

    def _prune(self, now: float) -> None:
        expired = [
            key
            for key, last_seen in self._last_seen.items()
            if (now - last_seen) > CONNTRACK_FLOW_TTL
        ]
        for key in expired:
            self._last_seen.pop(key, None)
            self._out_logged.discard(key)
            self._in_logged.discard(key)


def _fmt_stat(value: Optional[int]) -> str:
    return "n/a" if value is None else str(value)


class LinuxNatRedirector:
    """Backend WSL/Linux: DNAT di kernel, balasan dipulihkan oleh conntrack."""

    def __init__(
        self,
        iptables: Optional[Iptables],
        from_ip: str,
        to_ip: str,
        forwarded: bool = False,
        dry_run: bool = False,
        packet_log_level: int = logging.INFO,
    ) -> None:
        self._iptables = iptables
        self.from_ip = from_ip
        self.to_ip = to_ip
        self.forwarded = forwarded
        self.dry_run = dry_run
        self.packet_log_level = packet_log_level

        self._stop_event = threading.Event()
        self._flow_logger: Optional[ConntrackFlowLogger] = None
        self._lock_fd: Optional[int] = None
        self._installed = False
        self._stats: Dict[str, Tuple[Optional[int], Optional[int]]] = {}

    # -- lifecycle --------------------------------------------------------

    def setup(self) -> None:
        if self.dry_run:
            self._install_rules()
            return

        self._acquire_lock()
        # Bersihkan sisa aturan dari proses sebelumnya (mis. setelah SIGKILL).
        self._cleanup_rules(verbose=False)
        try:
            self._install_rules()
        except BaseException:
            self._cleanup_rules(verbose=False)
            self._release_lock()
            raise
        self._installed = True

    def start(self) -> None:
        if self.dry_run:
            return
        self._flow_logger = ConntrackFlowLogger(
            self._stop_event,
            self.from_ip,
            self.to_ip,
            self.packet_log_level,
        )
        self._flow_logger.start()

    def shutdown(self) -> None:
        self._stop_event.set()

        if self._flow_logger is not None:
            self._flow_logger.join(2.0)

        if self._installed:
            self._stats = {
                "out": self._chain_counters("nat", IPT_CHAIN_OUT, "DNAT"),
            }
            self._cleanup_rules(verbose=False)
            self._installed = False

        self._release_lock()

    def cleanup(self, verbose: bool = True) -> None:
        """Hapus aturan milik program (dipakai juga oleh --cleanup)."""
        self._cleanup_rules(verbose=verbose)

    def summary(self) -> str:
        out_pkts, out_bytes = self._stats.get("out", (None, None))
        dnat_flows = None
        replied_flows = None
        if self._flow_logger is not None and self._flow_logger.available:
            dnat_flows = self._flow_logger.out_flows
            replied_flows = self._flow_logger.in_flows
        return (
            "backend=linux-iptables out_packets={} out_bytes={} "
            "dnat_flows={} replied_flows={} (restore oleh conntrack)"
        ).format(
            _fmt_stat(out_pkts),
            _fmt_stat(out_bytes),
            _fmt_stat(dnat_flows),
            _fmt_stat(replied_flows),
        )

    # -- internal ---------------------------------------------------------

    def _ipt(self, table: str, args: Sequence[str], check: bool = True) -> Any:
        if self.dry_run:
            print("iptables -w 5 -t {} {}".format(table, " ".join(args)))
            return None
        if self._iptables is None:
            raise LinuxNatError("iptables tidak terdeteksi.")
        return self._iptables.run(table, args, check=check)

    def _acquire_lock(self) -> None:
        import fcntl

        try:
            fd = os.open(IPTABLES_LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o644)
        except OSError as exc:
            raise LinuxNatError(
                "Tidak dapat membuka lock file {}: {}. Jalankan dengan sudo."
                .format(IPTABLES_LOCK_PATH, exc)
            )

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise LinuxNatError(
                "Instance windivert_redirect lain sedang berjalan (lock {}). "
                "Hentikan proses tersebut terlebih dahulu.".format(
                    IPTABLES_LOCK_PATH
                )
            )

        os.ftruncate(fd, 0)
        os.write(fd, "{}\n".format(os.getpid()).encode("ascii", "ignore"))
        self._lock_fd = fd

    def _release_lock(self) -> None:
        if self._lock_fd is None:
            return
        try:
            os.close(self._lock_fd)
        finally:
            self._lock_fd = None

    def _install_rules(self) -> None:
        out_match = ["-d", self.from_ip]

        self._ipt("nat", ["-N", IPT_CHAIN_OUT])
        self._ipt(
            "nat",
            ["-A", IPT_CHAIN_OUT]
            + out_match
            + ["-j", "DNAT", "--to-destination", self.to_ip],
        )
        self._ipt(
            "nat",
            ["-I", "OUTPUT", "1"]
            + out_match
            + ["-j", IPT_CHAIN_OUT],
        )

        if self.forwarded:
            self._ipt("nat", ["-N", IPT_CHAIN_PRE])
            self._ipt(
                "nat",
                ["-A", IPT_CHAIN_PRE]
                + out_match
                + ["-j", "DNAT", "--to-destination", self.to_ip],
            )
            self._ipt(
                "nat",
                ["-I", "PREROUTING", "1"]
                + out_match
                + ["-j", IPT_CHAIN_PRE],
            )

    def _cleanup_rules(self, verbose: bool = False) -> None:
        out_match = ["-d", self.from_ip]

        jumps = [
            ("nat", ["-D", "OUTPUT"] + out_match + ["-j", IPT_CHAIN_OUT]),
            ("nat", ["-D", "PREROUTING"] + out_match + ["-j", IPT_CHAIN_PRE]),
        ]
        for table, args in jumps:
            self._ipt(table, args, check=False)

        chains = [
            ("nat", IPT_CHAIN_OUT),
            ("nat", IPT_CHAIN_PRE),
        ]
        for table, chain in chains:
            self._ipt(table, ["-F", chain], check=False)
            self._ipt(table, ["-X", chain], check=False)

        if verbose and not self.dry_run:
            remaining = [
                "{}:{}".format(table, chain)
                for table, chain in chains
                if self._chain_exists(table, chain)
            ]
            if remaining:
                LOGGER.warning(
                    "Sebagian chain masih ada: %s", ", ".join(remaining)
                )
            else:
                LOGGER.info("Aturan iptables milik program telah dibersihkan.")

    def _chain_exists(self, table: str, chain: str) -> bool:
        if self.dry_run or self._iptables is None:
            return False
        proc = self._iptables.run(table, ["-S", chain], check=False)
        return proc.returncode == 0

    def _chain_counters(
        self, table: str, chain: str, target: str
    ) -> Tuple[Optional[int], Optional[int]]:
        if self.dry_run or self._iptables is None:
            return None, None

        try:
            proc = self._iptables.run(
                table, ["-L", chain, "-v", "-n", "-x"], check=False
            )
        except LinuxNatError:
            return None, None

        if proc.returncode != 0:
            return None, None
        return self._sum_counters(proc.stdout, target)

    @staticmethod
    def _sum_counters(
        output: str, target: str
    ) -> Tuple[Optional[int], Optional[int]]:
        pkts = 0
        bytes_ = 0
        found = False

        for line in output.splitlines():
            parts = line.split()
            if (
                len(parts) >= 3
                and parts[0].isdigit()
                and parts[1].isdigit()
                and parts[2] == target
            ):
                pkts += int(parts[0])
                bytes_ += int(parts[1])
                found = True

        if not found:
            return None, None
        return pkts, bytes_


# ---------------------------------------------------------------------------
# CLI / environment
# ---------------------------------------------------------------------------


def _ipv4_argument(value: str) -> str:
    try:
        return str(ipaddress.IPv4Address(value))
    except ipaddress.AddressValueError:
        raise argparse.ArgumentTypeError("alamat IPv4 tidak valid: {!r}".format(value))


def build_filter(from_ip: str, to_ip: str) -> str:
    return (
        "(outbound and ip.DstAddr == {from_ip}) or "
        "(inbound and ip.SrcAddr == {to_ip})"
    ).format(from_ip=from_ip, to_ip=to_ip)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="windivert_redirect.py",
        description=(
            "1-to-1 DNAT IPv4: membelokkan semua paket outbound dari "
            "--from-ip ke --to-ip dan memulihkan alamat sumber balasannya. "
            "Backend Windows memakai pydivert/WinDivert; backend WSL/Linux "
            "memakai iptables NAT + conntrack."
        ),
        epilog=(
            "Contoh:\n"
            "  Windows   : python windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8\n"
            "  WSL/Linux : sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8\n"
            "  WSL/Linux : sudo python3 windivert_redirect.py --from-ip 10.0.0.5 --to-ip 10.0.0.9 "
            "--log-file redirect.log\n"
            "  WSL/Linux : sudo python3 windivert_redirect.py --cleanup\n"
            "\n"
            "Windows: jalankan sebagai Administrator. WSL/Linux: jalankan dengan sudo.\n"
            "Tekan Ctrl+C untuk berhenti (aturan iptables dibersihkan otomatis)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--from-ip",
        type=_ipv4_argument,
        default="192.168.0.2",
        help="IP tujuan awal yang akan dibelokkan (default: 192.168.0.2)",
    )
    parser.add_argument(
        "--to-ip",
        type=_ipv4_argument,
        default="8.8.8.8",
        help="IP tujuan pengganti (default: 8.8.8.8)",
    )
    parser.add_argument(
        "--all-inbound",
        action="store_true",
        help=(
            "(Windows) Tulis ulang SEMUA paket inbound dari --to-ip, bukan "
            "hanya balasan untuk flow yang di-redirect. Dapat mengganggu "
            "koneksi langsung ke --to-ip. Tidak didukung di WSL/Linux."
        ),
    )
    parser.add_argument(
        "--forwarded",
        action="store_true",
        help=(
            "(WSL/Linux) Juga DNAT paket forwarded yang masuk lewat "
            "PREROUTING, bukan hanya trafik lokal (OUTPUT)."
        ),
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help=(
            "(WSL/Linux) Hapus aturan iptables milik program yang tertinggal, "
            "lalu keluar. Perlu sudo."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "(WSL/Linux) Hanya tampilkan perintah iptables yang akan "
            "dijalankan; tidak mengubah apa pun dan tidak perlu sudo."
        ),
    )
    parser.add_argument(
        "--no-packet-log",
        action="store_true",
        help="Jangan log setiap paket; hanya log startup, error, dan ringkasan.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        help="Level logging (default: INFO)",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="Simpan log ke file ini juga (opsional).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s {}".format(__version__),
    )

    return parser.parse_args(argv)


def configure_logging(args: argparse.Namespace) -> None:
    level = getattr(logging, args.log_level)
    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(formatter)
    root.addHandler(console)

    if args.log_file:
        file_handler = logging.FileHandler(args.log_file, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)-7s %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        root.addHandler(file_handler)


def _local_ipv4_addresses() -> Set[str]:
    addresses: Set[str] = {"127.0.0.1"}
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    return addresses


def validate_targets(from_ip: str, to_ip: str) -> None:
    from_addr = ipaddress.IPv4Address(from_ip)
    to_addr = ipaddress.IPv4Address(to_ip)

    if from_addr == to_addr:
        raise ValueError("--from-ip dan --to-ip tidak boleh sama.")

    for name, addr in (("--from-ip", from_addr), ("--to-ip", to_addr)):
        if addr.is_unspecified:
            raise ValueError("{} tidak boleh 0.0.0.0.".format(name))
        if addr.is_multicast:
            raise ValueError("{} tidak boleh alamat multicast.".format(name))
        if addr == ipaddress.IPv4Address("255.255.255.255"):
            raise ValueError("{} tidak boleh alamat broadcast terbatas.".format(name))


def _warn_windows_local_targets(from_ip: str, to_ip: str) -> None:
    """Peringatan khusus backend WinDivert (loopback/IP lokal Windows)."""
    from_addr = ipaddress.IPv4Address(from_ip)
    to_addr = ipaddress.IPv4Address(to_ip)

    if from_addr.is_loopback or to_addr.is_loopback:
        LOGGER.warning(
            "Alamat loopback terdeteksi. WinDivert memperlakukan loopback "
            "sebagai outbound-only, sehingga reverse translation bisa gagal."
        )

    local_addresses = _local_ipv4_addresses()
    if from_ip in local_addresses:
        LOGGER.warning(
            "--from-ip %s adalah alamat lokal mesin ini; lalu lintas ke alamat "
            "ini bisa dianggap loopback dan tidak tertangkap di jalur inbound.",
            from_ip,
        )
    if to_ip in local_addresses:
        LOGGER.warning(
            "--to-ip %s adalah alamat lokal mesin ini; WinDivert mungkin tidak "
            "menangkap balasan loopback dengan benar.",
            to_ip,
        )


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_windows(args: argparse.Namespace) -> int:
    for enabled, name in (
        (args.cleanup, "--cleanup"),
        (args.dry_run, "--dry-run"),
        (args.forwarded, "--forwarded"),
    ):
        if enabled:
            LOGGER.error("%s hanya tersedia di backend Linux/WSL.", name)
            return 2

    _warn_windows_local_targets(args.from_ip, args.to_ip)

    if args.all_inbound:
        LOGGER.warning(
            "Mode --all-inbound aktif: SEMUA paket inbound dari %s akan "
            "diubah menjadi %s, termasuk koneksi langsung ke alamat tersebut.",
            args.to_ip,
            args.from_ip,
        )

    LOGGER.info(
        "1-to-1 DNAT IPv4 (windivert): %s -> %s", args.from_ip, args.to_ip
    )

    if not is_admin():
        LOGGER.error(
            "Hak Administrator diperlukan. Buka PowerShell/CMD sebagai "
            "Administrator, lalu jalankan ulang program ini."
        )
        return 2

    try:
        import pydivert
    except ImportError as exc:
        LOGGER.error(
            "pydivert belum terpasang. Install dengan: "
            "python -m pip install pydivert"
        )
        LOGGER.debug("Detail import: %s", exc)
        return 2

    LOGGER.info("pydivert %s", getattr(pydivert, "__version__", "unknown"))

    filter_expr = build_filter(args.from_ip, args.to_ip)
    try:
        check_result = pydivert.WinDivert.check_filter(filter_expr)
        valid, position, message = check_result
    except Exception as exc:
        LOGGER.debug("Tidak dapat memvalidasi filter: %s", exc)
    else:
        if not valid:
            LOGGER.error(
                "Filter WinDivert tidak valid: %s (posisi %s)",
                message,
                position,
            )
            return 2

    packet_log_level = logging.DEBUG if args.no_packet_log else logging.INFO
    redirector = Redirector(
        win_divert_factory=pydivert.WinDivert,
        from_ip=args.from_ip,
        to_ip=args.to_ip,
        all_inbound=args.all_inbound,
        packet_log_level=packet_log_level,
    )

    LOGGER.info("Filter: %s", redirector.filter_expr)
    if args.all_inbound:
        LOGGER.info("Mode inbound: semua paket dari %s ditulis ulang.", args.to_ip)
    else:
        LOGGER.info(
            "Mode inbound: hanya balasan untuk flow yang di-redirect."
        )
    LOGGER.info("Tekan Ctrl+C untuk berhenti.")

    try:
        redirector.start()
        while redirector.is_alive():
            redirector.join(0.5)
    except KeyboardInterrupt:
        LOGGER.info("Ctrl+C diterima; menghentikan WinDivert...")
    finally:
        redirector.shutdown()
        try:
            redirector.join(5.0)
        except KeyboardInterrupt:
            LOGGER.warning("Ctrl+C kedua diterima; keluar.")
        if redirector.is_alive():
            LOGGER.warning("Thread WinDivert belum berhenti setelah 5 detik.")

    if redirector.error is not None:
        LOGGER.error("Berhenti karena error: %s", redirector.error)
        return 1

    LOGGER.info("Selesai. %s", redirector.summary())
    return 0


def run_linux(args: argparse.Namespace) -> int:
    if args.all_inbound:
        LOGGER.error(
            "--all-inbound tidak didukung di WSL/Linux: backend ini memakai "
            "conntrack, yang otomatis memulihkan balasan hanya untuk flow "
            "yang di-DNAT. Paket dari %s untuk koneksi langsung tetap utuh.",
            args.to_ip,
        )
        return 2

    if not args.dry_run and os.geteuid() != 0:
        LOGGER.error(
            "Hak root diperlukan di WSL/Linux. Jalankan dengan sudo, contoh:\n"
            "  sudo python3 windivert_redirect.py --from-ip %s --to-ip %s",
            args.from_ip,
            args.to_ip,
        )
        return 2

    try:
        iptables = None if args.dry_run else Iptables.detect()
    except LinuxNatError as exc:
        LOGGER.error("%s", exc)
        return 2

    redirector = LinuxNatRedirector(
        iptables=iptables,
        from_ip=args.from_ip,
        to_ip=args.to_ip,
        forwarded=args.forwarded,
        dry_run=args.dry_run,
        packet_log_level=logging.DEBUG if args.no_packet_log else logging.INFO,
    )

    if args.cleanup:
        if args.dry_run:
            print("# Perintah pembersihan aturan (dry-run):")
        try:
            redirector.cleanup(verbose=True)
        except LinuxNatError as exc:
            LOGGER.error("%s", exc)
            return 1
        return 0

    LOGGER.info(
        "1-to-1 DNAT IPv4 (linux iptables): %s -> %s",
        args.from_ip,
        args.to_ip,
    )
    LOGGER.info(
        "Kernel: NAT + conntrack; balasan flow yang di-redirect dipulihkan "
        "otomatis."
    )
    if args.forwarded:
        LOGGER.info("Mode forwarded aktif: paket masuk (PREROUTING) juga di-DNAT.")
    else:
        LOGGER.info("Cakupan: trafik yang dibuat proses di dalam WSL/Linux (OUTPUT).")
    if args.dry_run:
        LOGGER.info("Dry-run: perintah berikut hanya ditampilkan.")
        print("# Perintah pemasangan aturan (dry-run):")

    stop_event = threading.Event()
    previous_handlers: Dict[int, Any] = {}

    if not args.dry_run:
        def _handle_stop(signum: int, frame: Any) -> None:
            stop_event.set()

        for sig_attr in ("SIGTERM", "SIGHUP"):
            sig = getattr(signal, sig_attr, None)
            if sig is None:
                continue
            try:
                previous_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _handle_stop)
            except (ValueError, OSError):
                pass

    try:
        redirector.setup()
        if args.dry_run:
            return 0

        redirector.start()
        LOGGER.info("Aturan NAT terpasang. Tekan Ctrl+C untuk berhenti.")

        try:
            while not stop_event.wait(0.5):
                pass
        except KeyboardInterrupt:
            LOGGER.info("Ctrl+C diterima; membersihkan aturan iptables...")
    except KeyboardInterrupt:
        LOGGER.info("Dibatalkan sebelum selesai; membersihkan aturan iptables...")
        return 130
    except LinuxNatError as exc:
        LOGGER.error("%s", exc)
        return 1
    finally:
        redirector.shutdown()
        for sig, handler in previous_handlers.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass

    LOGGER.info("Selesai. %s", redirector.summary())
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    try:
        configure_logging(args)
    except OSError as exc:
        print("Gagal membuka file log: {}".format(exc), file=sys.stderr)
        return 2

    try:
        validate_targets(args.from_ip, args.to_ip)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return 2

    if os.name == "nt":
        return run_windows(args)

    if sys.platform.startswith("linux"):
        return run_linux(args)

    LOGGER.error(
        "Platform %s tidak didukung. Program berjalan di Windows (WinDivert) "
        "atau WSL/Linux (iptables NAT).",
        sys.platform,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
