#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
=============================================================================
🤖 DISCORD HEADLESS AUTO-STREAMER (Go-Live & Viewer Full Gateway v3.0)
=============================================================================
Kiến trúc hoàn chỉnh chuẩn Discord Desktop Client:
1. Main Gateway v9: Identify, Voice State Update (Op 4), Stream Create (Op 18),
   Stream Delete (Op 19), Stream Watch (Op 20), Stream Ping (Op 21),
   Stream Set Paused (Op 22).
2. Voice Server Gateway v8 (cho Voice Channel & Go-Live Stream RTC):
   - Giữ nguyên port của endpoint (KHÔNG cắt bỏ `:port`).
   - Sử dụng `rtc_server_id` từ sự kiện `STREAM_CREATE` cho Stream RTC.
   - Đầy đủ Heartbeat v8 (`{"t": nonce, "seq_ack": seq_ack}`).
   - Thực hiện 74-byte UDP IP Discovery qua socket UDP thực tế.
   - Mã hóa gói tin RTP chuẩn `aead_aes256_gcm_rtpsize` / `aead_xchacha20_poly1305_rtpsize`.
   - Hỗ trợ bắt buộc giao thức mã hóa đầu cuối DAVE E2EE (Opcodes 21-31) qua `davey`.
   - Truyền khung âm thanh Opus tĩnh (`\xf8\xff\xfe`) & khung hình VP8 keepalive qua UDP.
3. Viewer gửi Op 20 `STREAM_WATCH` + kết nối Stream RTC + UDP để Discord xác nhận
   có người xem (`viewer_ids`) và tính giờ huy hiệu Streaming.
=============================================================================
"""

import asyncio
import json
import socket
import struct
import time
from typing import Callable, Optional

try:
    import requests
except ImportError:
    requests = None

try:
    import websockets
except ImportError:
    websockets = None

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None

try:
    import nacl.bindings
except ImportError:
    nacl = None

try:
    import davey
except ImportError:
    davey = None


DISCORD_API_BASE = "https://discord.com/api/v9"
DISCORD_GATEWAY = "wss://gateway.discord.gg/?v=9&encoding=json"
OPUS_SILENCE_FRAME = b"\xf8\xff\xfe"
# Khung hình VP8 keyframe tối thiểu 16x16 màu đen hợp lệ để giữ luồng video active
MINIMAL_VP8_KEYFRAME = (
    b"\x10\x00\x00\x9d\x01\x2a\x10\x00\x10\x00\x00\x47\x08\x85\x85\x88\x85\x84\x88\x00"
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def _is_ws_open(ws) -> bool:
    """Kiểm tra WebSocket còn mở (tương thích cả websockets <14 và >=14)."""
    if ws is None:
        return False
    if hasattr(ws, "closed"):
        return not ws.closed
    return getattr(ws, "close_code", None) is None


def check_token(token: str):
    """Kiểm tra token Discord có hợp lệ không và trả về thông tin user."""
    if not requests:
        return False, "Thiếu thư viện requests. Vui lòng chạy: pip install -r requirements.txt"

    headers = {
        "Authorization": token.strip(),
        "User-Agent": USER_AGENT,
    }

    try:
        res = requests.get(f"{DISCORD_API_BASE}/users/@me", headers=headers, timeout=10)
        if res.status_code == 200:
            user_data = res.json()
            username = user_data.get("username", "Unknown")
            discriminator = user_data.get("discriminator", "0")
            user_id = user_data.get("id", "")
            global_name = user_data.get("global_name") or username
            return True, {
                "id": user_id,
                "username": username,
                "global_name": global_name,
                "tag": f"{username}#{discriminator}" if discriminator != "0" else f"@{username}",
            }
        if res.status_code == 401:
            return False, "Token không hợp lệ (Mã 401 Unauthorized)."
        if res.status_code == 403:
            return False, "Tài khoản bị khóa hoặc yêu cầu xác minh điện thoại (403 Forbidden)."
        return False, f"Lỗi máy chủ Discord (Mã HTTP: {res.status_code})"
    except Exception as e:
        return False, f"Lỗi kết nối mạng: {e}"


def get_guild_channels(token: str, guild_id: str):
    """Lấy danh sách các kênh thoại (Voice Channels) trong Server."""
    if not requests:
        return []

    headers = {
        "Authorization": token.strip(),
        "User-Agent": USER_AGENT,
    }

    try:
        res = requests.get(
            f"{DISCORD_API_BASE}/guilds/{str(guild_id).strip()}/channels",
            headers=headers,
            timeout=10,
        )
        if res.status_code == 200:
            channels = res.json()
            return [c for c in channels if c.get("type") in (2, 13)]
        return []
    except Exception:
        return []


def get_user_profile_badges(token: str, user_id: str):
    """Lấy danh sách huy hiệu hiện tại trên hồ sơ Discord (chỉ dùng để chẩn đoán/theo dõi)."""
    if not requests or not token or not user_id:
        return None

    headers = {
        "Authorization": token.strip(),
        "User-Agent": USER_AGENT,
    }

    try:
        res = requests.get(
            f"{DISCORD_API_BASE}/users/{user_id}/profile?with_mutual_guilds=false",
            headers=headers,
            timeout=10,
        )
        if res.status_code == 200:
            data = res.json()
            return data.get("badges", [])
        return None
    except Exception:
        return None


def perform_udp_ip_discovery(sock: socket.socket, server_ip: str, server_port: int, ssrc: int):
    """
    Thực hiện bắt tay 74-byte UDP IP Discovery theo chuẩn Discord Voice Gateway.
    Trả về (external_ip, external_port).
    """
    packet = struct.pack(">HHI66x", 0x0001, 70, int(ssrc))
    last_err = None
    for _ in range(2):
        try:
            sock.sendto(packet, (server_ip, int(server_port)))
            data, _ = sock.recvfrom(128)
            if len(data) < 74:
                raise ValueError(f"Gói phản hồi IP Discovery quá ngắn: {len(data)} bytes")
            resp_type, _resp_len, _resp_ssrc, raw_ip, ext_port = struct.unpack(">HHI64sH", data[:74])
            if resp_type != 0x0002:
                raise ValueError(f"Loại gói IP Discovery không hợp lệ: {resp_type}")
            ext_ip = raw_ip.split(b"\x00", 1)[0].decode("utf-8")
            return ext_ip, int(ext_port)
        except Exception as e:
            last_err = e
    raise last_err


def build_rtpsize_aead_packet(
    payload_type: int,
    seq: int,
    timestamp: int,
    ssrc: int,
    payload: bytes,
    secret_key: bytes,
    mode: str,
    nonce_counter: int,
    marker: bool = False,
) -> bytes:
    """
    Đóng gói và mã hóa gói tin RTP theo chuẩn AEAD *_rtpsize của Discord Voice.
    Header RTP 12-byte đóng vai trò AAD (Additional Authenticated Data),
    4 byte cuối là bộ đếm nonce 32-bit big-endian.
    """
    pt_byte = (payload_type & 0x7F) | (0x80 if marker else 0x00)
    rtp_header = struct.pack(
        ">BBHII",
        0x80,
        pt_byte,
        seq & 0xFFFF,
        timestamp & 0xFFFFFFFF,
        ssrc & 0xFFFFFFFF,
    )
    nonce_suffix = struct.pack(">I", nonce_counter & 0xFFFFFFFF)

    if mode == "aead_aes256_gcm_rtpsize":
        if not AESGCM:
            raise RuntimeError("Thiếu thư viện cryptography cho aead_aes256_gcm_rtpsize")
        nonce_12 = nonce_suffix + b"\x00" * 8
        ciphertext = AESGCM(secret_key).encrypt(nonce_12, payload, rtp_header)
        return rtp_header + ciphertext + nonce_suffix

    if mode == "aead_xchacha20_poly1305_rtpsize":
        if not nacl:
            raise RuntimeError("Thiếu thư viện pynacl cho aead_xchacha20_poly1305_rtpsize")
        nonce_24 = nonce_suffix + b"\x00" * 20
        ciphertext = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
            payload, rtp_header, nonce_24, secret_key
        )
        return rtp_header + ciphertext + nonce_suffix

    raise ValueError(f"Chế độ mã hóa không được hỗ trợ: {mode}")


def select_encryption_mode(server_modes: list) -> str:
    """Chọn chế độ mã hóa AEAD hiện đại được Discord hỗ trợ."""
    preferred = []
    if AESGCM is not None:
        preferred.append("aead_aes256_gcm_rtpsize")
    if nacl is not None:
        preferred.append("aead_xchacha20_poly1305_rtpsize")

    for mode in preferred:
        if mode in server_modes:
            return mode

    raise RuntimeError(
        f"Không tìm thấy chế độ mã hóa phù hợp. Server hỗ trợ: {server_modes}. "
        f"Hãy cài đặt cryptography và pynacl."
    )


class VoiceMediaClient:
    """
    Kết nối Voice Gateway v8 + UDP Media + DAVE E2EE cho cả:
    - Kênh thoại chính (Voice Channel WS)
    - Kênh phát/xem Go-Live (Stream RTC WS)
    """

    def __init__(
        self,
        label: str,
        endpoint: str,
        server_id: str,
        user_id: str,
        session_id: str,
        token: str,
        dave_channel_id: str,
        is_stream_rtc: bool = False,
        is_streamer: bool = True,
        status_callback: Optional[Callable[[str, str], None]] = None,
        on_stream_ready: Optional[Callable[[], None]] = None,
        gateway_url_override: Optional[str] = None,
    ):
        self.label = label
        self.endpoint = endpoint.strip()
        self.server_id = str(server_id).strip()
        self.user_id = str(user_id).strip()
        self.session_id = str(session_id).strip()
        self.token = str(token).strip()
        self.dave_channel_id = str(dave_channel_id).strip()
        self.is_stream_rtc = is_stream_rtc
        self.is_streamer = is_streamer
        self.status_callback = status_callback
        self.on_stream_ready = on_stream_ready
        self.gateway_url_override = gateway_url_override

        self.running = False
        self.ws = None
        self.udp_sock = None
        self.server_ip = None
        self.server_port = None
        self.ssrc = 1
        self.video_ssrc = 2
        self.rtx_ssrc = 3
        self.secret_key = None
        self.encryption_mode = None
        self.seq_ack = -1

        self.protocol_selected = False
        self.dave_protocol_version = 0
        self.dave_session = None
        self.recognized_user_ids = {int(self.user_id)} if self.user_id.isdigit() else set()

        self.hb_task = None
        self.media_task = None
        self.close_code = None
        self.close_reason = ""
        self.manually_closed = False
        self._last_external_sender = None
        self._last_dave_reset_ts = 0.0

    def _log(self, code: str, msg: str):
        if self.status_callback:
            self.status_callback(code, f"[{self.label}] {msg}")

    def _init_dave_session(self, protocol_version: int):
        self.dave_protocol_version = int(protocol_version or 0)
        if not davey or self.dave_protocol_version <= 0:
            self.dave_session = None
            return None

        if self.dave_session is None:
            self.dave_session = davey.DaveSession(
                self.dave_protocol_version,
                int(self.user_id),
                int(self.dave_channel_id),
            )
        else:
            self.dave_session.reinit(
                self.dave_protocol_version,
                int(self.user_id),
                int(self.dave_channel_id),
            )
        if self._last_external_sender is not None:
            try:
                self.dave_session.set_external_sender(self._last_external_sender)
            except Exception:
                pass
        return self.dave_session

    async def _send_dave_key_package(self, ws):
        if not self.dave_session or not _is_ws_open(ws):
            return
        try:
            key_pkg = self.dave_session.get_serialized_key_package()
            await ws.send(bytes([26]) + key_pkg)
        except Exception:
            pass

    async def _handle_binary_dave(self, ws, raw: bytes):
        if len(raw) < 3:
            return
        seq = struct.unpack_from(">H", raw, 0)[0]
        self.seq_ack = max(self.seq_ack, seq)
        op = raw[2]
        payload = raw[3:]

        if not self.dave_session:
            return

        if op == 25:
            # DAVE_MLS_EXTERNAL_SENDER_PACKAGE
            self._last_external_sender = payload
            try:
                self.dave_session.set_external_sender(payload)
            except Exception:
                pass
            return

        if op == 27:
            # DAVE_MLS_PROPOSALS
            if len(payload) < 1:
                return
            op_byte = payload[0]
            proposals = payload[1:]
            op_type = (
                davey.ProposalsOperationType.revoke
                if op_byte == 1
                else davey.ProposalsOperationType.append
            )
            expected = list(self.recognized_user_ids) if self.recognized_user_ids else None
            commit_welcome = None
            try:
                commit_welcome = self.dave_session.process_proposals(op_type, proposals, expected)
            except Exception:
                try:
                    commit_welcome = self.dave_session.process_proposals(op_type, proposals, None)
                except Exception:
                    return
            if commit_welcome is not None:
                try:
                    msg = bytes([28]) + commit_welcome.commit + (commit_welcome.welcome or b"")
                    await ws.send(msg)
                except Exception:
                    pass
            return

        if op == 29:
            # DAVE_MLS_ANNOUNCE_COMMIT_TRANSITION
            if len(payload) < 2:
                return
            transition_id = struct.unpack_from(">H", payload, 0)[0]
            commit = payload[2:]
            try:
                prepared = self.dave_session.process_commit(commit)
                if prepared:
                    self.dave_session.prepare_transition(transition_id, self.dave_protocol_version)
                    if transition_id == 0:
                        self.dave_session.execute_transition(0)
                    else:
                        await ws.send(json.dumps({"op": 23, "d": {"transition_id": transition_id}}))
                elif transition_id != 0:
                    await ws.send(json.dumps({"op": 23, "d": {"transition_id": transition_id}}))
            except Exception as e:
                self._log("DAVE_WARN", f"DAVE Op {op} error: {e}")
                now = time.time()
                if now - self._last_dave_reset_ts >= 5.0:
                    self._last_dave_reset_ts = now
                    try:
                        await ws.send(json.dumps({"op": 31, "d": {"transition_id": transition_id}}))
                        self._init_dave_session(self.dave_protocol_version)
                        await self._send_dave_key_package(ws)
                    except Exception:
                        pass
            return

        if op == 30:
            # DAVE_MLS_WELCOME
            if len(payload) < 2:
                return
            transition_id = struct.unpack_from(">H", payload, 0)[0]
            welcome = payload[2:]
            recognized = list(self.recognized_user_ids) if self.recognized_user_ids else None
            try:
                try:
                    self.dave_session.process_welcome(welcome, recognized)
                except Exception:
                    self.dave_session.process_welcome(welcome, None)
                self.dave_session.prepare_transition(transition_id, self.dave_protocol_version)
                if transition_id == 0:
                    self.dave_session.execute_transition(0)
                else:
                    await ws.send(json.dumps({"op": 23, "d": {"transition_id": transition_id}}))
            except Exception as e:
                self._log("DAVE_WARN", f"DAVE Op {op} error: {e}")
                now = time.time()
                if now - self._last_dave_reset_ts >= 5.0:
                    self._last_dave_reset_ts = now
                    try:
                        await ws.send(json.dumps({"op": 31, "d": {"transition_id": transition_id}}))
                        self._init_dave_session(self.dave_protocol_version)
                        await self._send_dave_key_package(ws)
                    except Exception:
                        pass
            return

    async def _media_udp_loop(self):
        """Gửi gói tin RTP Opus tĩnh (và video VP8 tối thiểu khi phát Go-Live) qua UDP."""
        audio_seq = 0
        audio_ts = 0
        video_seq = 0
        video_ts = 0
        nonce_counter = 1

        try:
            # Gửi 5 gói Opus silence ban đầu để thông NAT và kích hoạt đường truyền SFU
            for _ in range(5):
                if not self.running or not self.udp_sock or not self.secret_key:
                    break
                opus_frame = self._maybe_dave_encrypt_audio(OPUS_SILENCE_FRAME)
                pkt = build_rtpsize_aead_packet(
                    payload_type=120,
                    seq=audio_seq,
                    timestamp=audio_ts,
                    ssrc=self.ssrc,
                    payload=opus_frame,
                    secret_key=self.secret_key,
                    mode=self.encryption_mode,
                    nonce_counter=nonce_counter,
                )
                self.udp_sock.sendto(pkt, (self.server_ip, self.server_port))
                audio_seq = (audio_seq + 1) & 0xFFFF
                audio_ts = (audio_ts + 960) & 0xFFFFFFFF
                nonce_counter += 1
                await asyncio.sleep(0.02)

            tick = 0
            while self.running and self.udp_sock and self.secret_key:
                if self.is_stream_rtc and self.is_streamer:
                    # Streamer: gửi Opus silence mỗi 200ms + khung VP8 mỗi 1 giây
                    opus_frame = self._maybe_dave_encrypt_audio(OPUS_SILENCE_FRAME)
                    audio_pkt = build_rtpsize_aead_packet(
                        payload_type=120,
                        seq=audio_seq,
                        timestamp=audio_ts,
                        ssrc=self.ssrc,
                        payload=opus_frame,
                        secret_key=self.secret_key,
                        mode=self.encryption_mode,
                        nonce_counter=nonce_counter,
                    )
                    self.udp_sock.sendto(audio_pkt, (self.server_ip, self.server_port))
                    audio_seq = (audio_seq + 1) & 0xFFFF
                    audio_ts = (audio_ts + 9600) & 0xFFFFFFFF
                    nonce_counter += 1

                    if tick % 5 == 0:
                        # Gói tin VP8: 1-byte VP8 payload descriptor (0x10 = start of partition) + VP8 frame
                        vp8_payload = self._maybe_dave_encrypt_video(MINIMAL_VP8_KEYFRAME)
                        rtp_vp8 = b"\x10" + vp8_payload
                        video_pkt = build_rtpsize_aead_packet(
                            payload_type=101,
                            seq=video_seq,
                            timestamp=video_ts,
                            ssrc=self.video_ssrc,
                            payload=rtp_vp8,
                            secret_key=self.secret_key,
                            mode=self.encryption_mode,
                            nonce_counter=nonce_counter,
                            marker=True,
                        )
                        self.udp_sock.sendto(video_pkt, (self.server_ip, self.server_port))
                        video_seq = (video_seq + 1) & 0xFFFF
                        video_ts = (video_ts + 90000) & 0xFFFFFFFF
                        nonce_counter += 1

                    tick += 1
                    await asyncio.sleep(0.2)
                else:
                    # Voice WS & Viewer Stream RTC: giữ kết nối UDP sống mỗi 5 giây
                    opus_frame = self._maybe_dave_encrypt_audio(OPUS_SILENCE_FRAME)
                    pkt = build_rtpsize_aead_packet(
                        payload_type=120,
                        seq=audio_seq,
                        timestamp=audio_ts,
                        ssrc=self.ssrc,
                        payload=opus_frame,
                        secret_key=self.secret_key,
                        mode=self.encryption_mode,
                        nonce_counter=nonce_counter,
                    )
                    self.udp_sock.sendto(pkt, (self.server_ip, self.server_port))
                    audio_seq = (audio_seq + 1) & 0xFFFF
                    audio_ts = (audio_ts + 960) & 0xFFFFFFFF
                    nonce_counter += 1
                    await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            if self.running:
                self._log("UDP_WARN", f"Lỗi vòng lặp UDP: {e}")

    def _maybe_dave_encrypt_audio(self, opus_frame: bytes) -> bytes:
        if self.dave_session and self.dave_session.ready and self.dave_session.can_encrypt:
            try:
                return self.dave_session.encrypt_opus(opus_frame)
            except Exception:
                return opus_frame
        return opus_frame

    def _maybe_dave_encrypt_video(self, vp8_frame: bytes) -> bytes:
        if self.dave_session and self.dave_session.ready and self.dave_session.can_encrypt:
            try:
                return self.dave_session.encrypt(
                    davey.MediaType.video, davey.Codec.vp8, vp8_frame
                )
            except Exception:
                return vp8_frame
        return vp8_frame

    async def run(self):
        """Chạy vòng đời kết nối Voice Gateway v8. Trả về (close_code, close_reason)."""
        self.running = True
        self.close_code = None
        self.close_reason = ""
        self.protocol_selected = False

        if self.gateway_url_override:
            ws_url = self.gateway_url_override
        else:
            ep = self.endpoint.rstrip("/")
            ws_url = f"wss://{ep}/?v=8"

        try:
            async with websockets.connect(ws_url, max_size=5_000_000) as ws:
                self.ws = ws

                # 1. Nhận Hello (Opcode 8)
                hello_raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                hello_msg = json.loads(hello_raw)
                if hello_msg.get("op") != 8:
                    raise RuntimeError(f"Gói đầu tiên không phải Voice Hello: {hello_msg}")
                interval = hello_msg["d"]["heartbeat_interval"] / 1000.0

                async def heartbeat_loop():
                    try:
                        while self.running and _is_ws_open(ws):
                            await asyncio.sleep(interval)
                            if not self.running or not _is_ws_open(ws):
                                break
                            await ws.send(
                                json.dumps(
                                    {
                                        "op": 3,
                                        "d": {
                                            "t": int(time.time() * 1000),
                                            "seq_ack": self.seq_ack,
                                        },
                                    }
                                )
                            )
                    except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
                        pass
                    except Exception:
                        pass

                self.hb_task = asyncio.create_task(heartbeat_loop())

                # 2. Gửi Identify (Opcode 0) kèm max_dave_protocol_version
                identify_d = {
                    "server_id": self.server_id,
                    "user_id": self.user_id,
                    "session_id": self.session_id,
                    "token": self.token,
                    "video": bool(self.is_stream_rtc and self.is_streamer),
                    "max_dave_protocol_version": 1 if davey is not None else 0,
                }
                if self.is_stream_rtc and self.is_streamer:
                    identify_d["streams"] = [{"type": "screen", "rid": "100", "quality": 100}]

                await ws.send(json.dumps({"op": 0, "d": identify_d}))

                # 3. Lắng nghe các gói tin JSON & Binary từ Voice Server
                while self.running:
                    msg_raw = await ws.recv()

                    if isinstance(msg_raw, (bytes, bytearray)):
                        await self._handle_binary_dave(ws, bytes(msg_raw))
                        continue

                    msg = json.loads(msg_raw)
                    if "seq" in msg and msg["seq"] is not None:
                        self.seq_ack = max(self.seq_ack, int(msg["seq"]))

                    op = msg.get("op")
                    d = msg.get("d") or {}

                    if op == 2:
                        # READY: thực hiện UDP IP Discovery & gửi Select Protocol DUY NHẤT 1 lần
                        self.server_ip = d["ip"]
                        self.server_port = int(d["port"])
                        self.ssrc = int(d["ssrc"])
                        self.video_ssrc = self.ssrc + 1
                        self.rtx_ssrc = self.ssrc + 2
                        modes = d.get("modes", [])

                        if self.protocol_selected:
                            continue

                        self.encryption_mode = select_encryption_mode(modes)

                        if self.udp_sock is None:
                            self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            self.udp_sock.settimeout(5.0)

                        ext_ip, ext_port = await asyncio.to_thread(
                            perform_udp_ip_discovery,
                            self.udp_sock,
                            self.server_ip,
                            self.server_port,
                            self.ssrc,
                        )

                        select_data = {
                            "address": ext_ip,
                            "port": ext_port,
                            "mode": self.encryption_mode,
                        }
                        if self.is_stream_rtc and self.is_streamer:
                            select_data["codecs"] = [
                                {
                                    "name": "opus",
                                    "type": "audio",
                                    "priority": 1000,
                                    "payload_type": 120,
                                },
                                {
                                    "name": "VP8",
                                    "type": "video",
                                    "priority": 1000,
                                    "payload_type": 101,
                                    "rtx_payload_type": 102,
                                },
                            ]

                        await ws.send(
                            json.dumps(
                                {
                                    "op": 1,
                                    "d": {
                                        "protocol": "udp",
                                        "data": select_data,
                                    },
                                }
                            )
                        )
                        self.protocol_selected = True
                        self._log(
                            "UDP_DISCOVERY",
                            f"Đã thông UDP ({ext_ip}:{ext_port}) ➔ {self.server_ip}:{self.server_port} | Mã hóa: {self.encryption_mode}",
                        )

                    elif op == 4:
                        # SESSION_DESCRIPTION: nhận secret_key & dave_protocol_version
                        self.secret_key = bytes(d["secret_key"])
                        if d.get("mode"):
                            self.encryption_mode = d["mode"]

                        dave_ver = int(d.get("dave_protocol_version", 0) or 0)
                        if dave_ver > 0 and davey is not None:
                            self._init_dave_session(dave_ver)
                            await self._send_dave_key_package(ws)
                            self._log("DAVE_INIT", f"Đã bật mã hóa DAVE E2EE v{dave_ver} và gửi MLS Key Package!")

                        if self.is_stream_rtc and self.is_streamer:
                            # Khai báo Video SSRC (Opcode 12)
                            await ws.send(
                                json.dumps(
                                    {
                                        "op": 12,
                                        "d": {
                                            "audio_ssrc": self.ssrc,
                                            "video_ssrc": self.video_ssrc,
                                            "rtx_ssrc": self.rtx_ssrc,
                                            "streams": [
                                                {
                                                    "type": "video",
                                                    "rid": "100",
                                                    "ssrc": self.video_ssrc,
                                                    "rtx_ssrc": self.rtx_ssrc,
                                                    "active": True,
                                                    "quality": 100,
                                                    "max_bitrate": 2500000,
                                                    "max_framerate": 15,
                                                    "max_resolution": {
                                                        "type": "fixed",
                                                        "width": 1280,
                                                        "height": 720,
                                                    },
                                                }
                                            ],
                                        },
                                    }
                                )
                            )
                            # Speaking (Opcode 5)
                            await ws.send(
                                json.dumps(
                                    {
                                        "op": 5,
                                        "d": {"speaking": 1, "delay": 0, "ssrc": self.ssrc},
                                    }
                                )
                            )
                            self._log(
                                "STREAM_LIVE",
                                "🔴 LUỒNG GO-LIVE ĐÃ KẾT NỐI UDP MEDIA & SSRC THÀNH CÔNG!",
                            )
                        else:
                            await ws.send(
                                json.dumps(
                                    {
                                        "op": 5,
                                        "d": {"speaking": 0, "delay": 0, "ssrc": self.ssrc},
                                    }
                                )
                            )
                            self._log(
                                "VOICE_ACTIVE",
                                "✔ Đã xác thực UDP Media thành công trên máy chủ Discord!",
                            )

                        # Khởi động luồng gửi gói RTP qua UDP
                        if self.media_task and not self.media_task.done():
                            self.media_task.cancel()
                        self.media_task = asyncio.create_task(self._media_udp_loop())

                        if self.on_stream_ready:
                            self.on_stream_ready()

                    elif op == 11:
                        # CLIENTS_CONNECT
                        for uid in d.get("user_ids", []):
                            self.recognized_user_ids.add(int(uid))

                    elif op == 13:
                        # CLIENT_DISCONNECT
                        uid = d.get("user_id")
                        if uid is not None:
                            self.recognized_user_ids.discard(int(uid))

                    elif op == 21:
                        # DAVE_PREPARE_TRANSITION
                        transition_id = int(d.get("transition_id", 0))
                        proto_ver = int(d.get("protocol_version", 0))
                        self.dave_protocol_version = proto_ver
                        if self.dave_session:
                            try:
                                self.dave_session.prepare_transition(transition_id, proto_ver)
                                if transition_id == 0:
                                    self.dave_session.execute_transition(0)
                            except Exception:
                                pass
                        if transition_id != 0:
                            await ws.send(
                                json.dumps({"op": 23, "d": {"transition_id": transition_id}})
                            )

                    elif op == 22:
                        # DAVE_EXECUTE_TRANSITION
                        transition_id = int(d.get("transition_id", 0))
                        if self.dave_session:
                            try:
                                self.dave_session.execute_transition(transition_id)
                            except Exception:
                                pass

                    elif op == 24:
                        # DAVE_PREPARE_EPOCH
                        epoch = int(d.get("epoch", 0))
                        proto_ver = int(d.get("protocol_version", 1))
                        if epoch == 1 and davey is not None:
                            try:
                                self._init_dave_session(proto_ver)
                                await self._send_dave_key_package(ws)
                            except Exception:
                                pass

        except websockets.exceptions.ConnectionClosed as e:
            self.close_code = e.code
            self.close_reason = e.reason or ""
            if self.running:
                self._log(
                    "VOICE_CLOSED",
                    f"Voice WebSocket đóng (Mã {e.code}: {self.close_reason or 'không rõ'})",
                )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            if self.running:
                self._log("VOICE_ERR", f"Lỗi Voice/Media WebSocket: {e}")
        finally:
            await self.close(manual=False)

        return self.close_code, self.close_reason

    async def close(self, manual: bool = True):
        if manual:
            self.manually_closed = True
        self.running = False
        if self.media_task and not self.media_task.done():
            self.media_task.cancel()
        if self.hb_task and not self.hb_task.done():
            self.hb_task.cancel()
        if self.ws and _is_ws_open(self.ws):
            try:
                await self.ws.close(1000)
            except Exception:
                pass
        if self.udp_sock:
            try:
                self.udp_sock.close()
            except Exception:
                pass
            self.udp_sock = None


class HeadlessStreamBot:
    """
    Quản lý Main Gateway v9 và điều phối VoiceMediaClient cho Streamer / Viewer.
    """

    def __init__(
        self,
        token: str,
        guild_id: str,
        channel_id: str,
        is_streamer: bool = True,
        shared_state: Optional[dict] = None,
        main_gateway_url: Optional[str] = None,
        voice_gateway_url_override: Optional[str] = None,
    ):
        self.token = token.strip()
        self.guild_id = str(guild_id).strip()
        self.channel_id = str(channel_id).strip()
        self.is_streamer = is_streamer
        self.shared_state = shared_state if shared_state is not None else {}
        self.main_gateway_url = main_gateway_url or DISCORD_GATEWAY
        self.voice_gateway_url_override = voice_gateway_url_override

        self.running = False
        self.ws = None
        self.user_id = None
        self.gateway_session_id = None
        self.voice_session_id = None
        self.heartbeat_interval = 41.25

        self.voice_endpoint = None
        self.voice_token = None
        self.voice_client: Optional[VoiceMediaClient] = None
        self.voice_task: Optional[asyncio.Task] = None

        self.stream_key = None
        self.rtc_server_id = None
        self.rtc_channel_id = None
        self.stream_endpoint = None
        self.stream_token = None
        self.stream_client: Optional[VoiceMediaClient] = None
        self.stream_task: Optional[asyncio.Task] = None

        self.hb_task: Optional[asyncio.Task] = None
        self.stream_ping_task: Optional[asyncio.Task] = None
        self.viewer_watch_task: Optional[asyncio.Task] = None

        self._active_voice_creds = None
        self._active_stream_creds = None
        self._voice_backoff = 5.0
        self._stream_backoff = 5.0
        self._last_rewatch_trigger_ts = 0.0
        self._rewatch_lock = asyncio.Lock()

    def _role_tag(self) -> str:
        return "STREAMER" if self.is_streamer else "VIEWER"

    def _emit(self, status_callback, code: str, msg: str):
        if status_callback:
            status_callback(code, msg)

    async def _close_media_clients(self):
        if self.voice_task and not self.voice_task.done():
            self.voice_task.cancel()
        self.voice_task = None
        if self.voice_client:
            await self.voice_client.close(manual=True)
            self.voice_client = None
        self._active_voice_creds = None

        if self.stream_task and not self.stream_task.done():
            self.stream_task.cancel()
        self.stream_task = None
        if self.stream_client:
            await self.stream_client.close(manual=True)
            self.stream_client = None
        self._active_stream_creds = None

    async def _ensure_viewer_watching(self, status_callback, force: bool = False):
        async with self._rewatch_lock:
            stream_key = self.shared_state.get("stream_key")
            target_rtc_id = self.shared_state.get("rtc_server_id")
            if (
                not self.is_streamer
                and stream_key
                and self.running
                and _is_ws_open(self.ws)
            ):
                already_on_target = bool(
                    self.stream_client
                    and self.stream_client.running
                    and (not target_rtc_id or str(self.stream_client.server_id) == str(target_rtc_id))
                )
                if already_on_target and not force:
                    return

                if self.stream_task and not self.stream_task.done():
                    self.stream_task.cancel()
                self.stream_task = None
                if self.stream_client:
                    await self.stream_client.close(manual=True)
                    self.stream_client = None
                self.stream_endpoint = None
                self.stream_token = None
                self._active_stream_creds = None
                await asyncio.sleep(1.0)

                if not self.running or not _is_ws_open(self.ws):
                    return
                self.stream_key = stream_key
                try:
                    await self.ws.send(json.dumps({"op": 20, "d": {"stream_key": stream_key}}))
                    self._emit(
                        status_callback,
                        "STREAM_WATCH",
                        f"👁️ Đã gửi Op 20 STREAM_WATCH để vào xem stream: {stream_key}",
                    )
                except Exception:
                    pass

    async def _maybe_start_voice_client(self, status_callback):
        if not (self.voice_endpoint and self.voice_token and self.voice_session_id and self.user_id):
            return

        creds = (self.voice_endpoint, self.voice_token, self.voice_session_id)
        if creds == self._active_voice_creds and self.voice_client and self.voice_client.running:
            return

        if self.voice_task and not self.voice_task.done():
            self.voice_task.cancel()
        if self.voice_client:
            await self.voice_client.close(manual=True)

        self._active_voice_creds = creds

        def _on_voice_ready():
            self._voice_backoff = 5.0
            if not self.is_streamer and self.shared_state.get("stream_key"):
                asyncio.create_task(self._ensure_viewer_watching(status_callback))

        client = VoiceMediaClient(
            label=f"{self._role_tag()}-VOICE",
            endpoint=self.voice_endpoint,
            server_id=self.guild_id,
            user_id=self.user_id,
            session_id=self.voice_session_id,
            token=self.voice_token,
            dave_channel_id=self.channel_id,
            is_stream_rtc=False,
            is_streamer=self.is_streamer,
            status_callback=status_callback,
            on_stream_ready=_on_voice_ready,
            gateway_url_override=self.voice_gateway_url_override,
        )
        self.voice_client = client

        async def _runner():
            code, _reason = await client.run()
            if client.manually_closed or not self.running:
                return
            if code in (4006, 4009, 4014, 4015, 4021, 1006, None) and _is_ws_open(self.ws):
                delay = 30.0 if code == 4021 else self._voice_backoff
                self._voice_backoff = min(30.0, self._voice_backoff * 2)
                self.voice_token = None
                self.voice_endpoint = None
                self._active_voice_creds = None
                self._emit(
                    status_callback,
                    "VOICE_REFRESH",
                    f"Session Voice cần làm mới (code={code}). Đợi {int(delay)}s rồi xin lại Voice Server...",
                )
                await asyncio.sleep(delay)
                if self.running and _is_ws_open(self.ws):
                    await self.ws.send(
                        json.dumps(
                            {
                                "op": 4,
                                "d": {
                                    "guild_id": self.guild_id,
                                    "channel_id": self.channel_id,
                                    "self_mute": not self.is_streamer,
                                    "self_deaf": not self.is_streamer,
                                    "self_video": False,
                                },
                            }
                        )
                    )

        self.voice_task = asyncio.create_task(_runner())

    async def _maybe_start_stream_client(self, status_callback):
        if not (
            self.stream_endpoint
            and self.stream_token
            and self.rtc_server_id
            and self.voice_session_id
            and self.user_id
        ):
            return

        creds = (self.stream_endpoint, self.stream_token, self.rtc_server_id, self.voice_session_id)
        if creds == self._active_stream_creds and self.stream_client and self.stream_client.running:
            return

        if self.stream_task and not self.stream_task.done():
            self.stream_task.cancel()
        if self.stream_client:
            await self.stream_client.close(manual=True)

        self._active_stream_creds = creds

        def _on_ready():
            self._stream_backoff = 5.0
            if self.is_streamer and self.stream_key and _is_ws_open(self.ws):
                asyncio.create_task(self._send_unpause(status_callback))

        client = VoiceMediaClient(
            label=f"{self._role_tag()}-STREAM",
            endpoint=self.stream_endpoint,
            server_id=self.rtc_server_id,
            user_id=self.user_id,
            session_id=self.voice_session_id,
            token=self.stream_token,
            dave_channel_id=self.rtc_channel_id or self.channel_id,
            is_stream_rtc=True,
            is_streamer=self.is_streamer,
            status_callback=status_callback,
            on_stream_ready=_on_ready,
            gateway_url_override=self.voice_gateway_url_override,
        )
        self.stream_client = client

        async def _runner():
            code, _reason = await client.run()
            if client.manually_closed or not self.running:
                return
            if code in (4006, 4009, 4014, 4015, 4021, 1006, None) and _is_ws_open(self.ws):
                delay = 30.0 if code == 4021 else self._stream_backoff
                self._stream_backoff = min(30.0, self._stream_backoff * 2)
                self.stream_token = None
                self.stream_endpoint = None
                self._active_stream_creds = None
                self._emit(
                    status_callback,
                    "STREAM_REFRESH",
                    f"Stream RTC cần làm mới (code={code}). Đợi {int(delay)}s rồi xin lại Stream Server...",
                )
                await asyncio.sleep(delay)
                if self.running and _is_ws_open(self.ws):
                    if self.is_streamer:
                        await self.ws.send(
                            json.dumps(
                                {
                                    "op": 18,
                                    "d": {
                                        "type": "guild",
                                        "guild_id": self.guild_id,
                                        "channel_id": self.channel_id,
                                        "preferred_region": None,
                                    },
                                }
                            )
                        )
                    elif self.stream_key and self.voice_client and self.voice_client.running:
                        await self.ws.send(
                            json.dumps({"op": 20, "d": {"stream_key": self.stream_key}})
                        )

        self.stream_task = asyncio.create_task(_runner())

    async def _send_unpause(self, status_callback):
        try:
            if self.stream_key and _is_ws_open(self.ws):
                await self.ws.send(
                    json.dumps(
                        {
                            "op": 22,
                            "d": {"stream_key": self.stream_key, "paused": False},
                        }
                    )
                )
                self._emit(
                    status_callback,
                    "STREAM_UNPAUSED",
                    "Đã gửi Op 22 (paused=False) để luồng Stream phát sóng liên tục!",
                )
        except Exception:
            pass

    async def _stream_ping_loop(self, ws):
        try:
            while self.running and _is_ws_open(ws):
                await asyncio.sleep(45.0)
                if not self.running or not _is_ws_open(ws):
                    break
                if self.is_streamer and self.stream_key:
                    await ws.send(json.dumps({"op": 21, "d": {"stream_key": self.stream_key}}))
        except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
            pass
        except Exception:
            pass

    async def _viewer_watch_when_ready(self, ws, status_callback):
        try:
            evt: Optional[asyncio.Event] = self.shared_state.get("stream_ready_event")
            if evt is not None:
                await asyncio.wait_for(evt.wait(), timeout=30.0)
            await asyncio.sleep(0.5)
            await self._ensure_viewer_watching(status_callback)
        except asyncio.TimeoutError:
            self._emit(
                status_callback,
                "WARN",
                "Viewer chờ Streamer tạo luồng Stream quá 30s chưa thấy phản hồi.",
            )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            self._emit(status_callback, "WARN", f"Lỗi gửi STREAM_WATCH: {e}")

    async def run(self, status_callback=None, max_duration: Optional[int] = None):
        if not websockets:
            self._emit(
                status_callback,
                "ERROR",
                "Thiếu thư viện websockets. Vui lòng chạy: pip install -r requirements.txt",
            )
            return

        self.running = True
        start_time = time.time()
        role_str = "Streamer" if self.is_streamer else "Viewer (Alt)"
        stream_create_sent = False
        viewer_watch_started = False

        if not self.is_streamer:
            self.shared_state["viewer_rewatch_cb"] = lambda force=False: asyncio.create_task(
                self._ensure_viewer_watching(status_callback, force=force)
            )

        while self.running:
            if max_duration and (time.time() - start_time) >= max_duration:
                self._emit(
                    status_callback,
                    "ROTATE",
                    f"Đã hoàn thành phiên {max_duration // 3600}h {((max_duration % 3600) // 60)}m. Đang bàn giao phiên mới...",
                )
                break

            if self.is_streamer:
                self.shared_state["rtc_server_id"] = None
                evt = self.shared_state.get("stream_ready_event")
                if evt is not None:
                    evt.clear()

            try:
                self._emit(
                    status_callback,
                    "CONNECTING",
                    f"Đang kết nối Main Gateway Discord cho {role_str}...",
                )

                async with websockets.connect(self.main_gateway_url, max_size=10_000_000) as ws:
                    self.ws = ws
                    self.voice_session_id = None
                    self.voice_endpoint = None
                    self.voice_token = None
                    self.rtc_server_id = None
                    self.stream_endpoint = None
                    self.stream_token = None
                    stream_create_sent = False
                    viewer_watch_started = False

                    hello_raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                    hello = json.loads(hello_raw)
                    self.heartbeat_interval = hello["d"]["heartbeat_interval"] / 1000.0

                    self.hb_task = asyncio.create_task(self._main_heartbeat_loop(ws))
                    if self.is_streamer:
                        self.stream_ping_task = asyncio.create_task(self._stream_ping_loop(ws))

                    identify_payload = {
                        "op": 2,
                        "d": {
                            "token": self.token,
                            "capabilities": 16381,
                            "properties": {
                                "os": "Windows",
                                "browser": "Discord Client",
                                "release_channel": "stable",
                                "client_version": "1.0.9168",
                                "os_version": "10.0.19045",
                            },
                            "presence": {
                                "status": "online",
                                "since": 0,
                                "activities": [],
                                "afk": False,
                            },
                        },
                    }
                    await ws.send(json.dumps(identify_payload))

                    while self.running:
                        if max_duration:
                            remaining = max_duration - (time.time() - start_time)
                            if remaining <= 0:
                                break
                            recv_timeout = min(60.0, max(0.1, remaining))
                        else:
                            recv_timeout = 60.0

                        try:
                            msg_raw = await asyncio.wait_for(ws.recv(), timeout=recv_timeout)
                        except asyncio.TimeoutError:
                            continue

                        msg = json.loads(msg_raw)
                        op = msg.get("op")
                        t = msg.get("t")
                        d = msg.get("d") or {}

                        if t == "READY":
                            self.gateway_session_id = d.get("session_id")
                            self.user_id = d.get("user", {}).get("id")
                            username = d.get("user", {}).get("username")
                            self._emit(
                                status_callback,
                                "READY",
                                f"Đã đăng nhập thành công: @{username}",
                            )

                            # Gửi Op 4 để tham gia kênh thoại ngay
                            await ws.send(
                                json.dumps(
                                    {
                                        "op": 4,
                                        "d": {
                                            "guild_id": self.guild_id,
                                            "channel_id": self.channel_id,
                                            "self_mute": not self.is_streamer,
                                            "self_deaf": not self.is_streamer,
                                            "self_video": False,
                                        },
                                    }
                                )
                            )

                        elif t == "VOICE_STATE_UPDATE":
                            if str(d.get("user_id")) == str(self.user_id):
                                joined_channel = str(d.get("channel_id") or "")
                                if joined_channel == self.channel_id:
                                    v_sid = d.get("session_id")
                                    if v_sid:
                                        self.voice_session_id = v_sid
                                    await self._maybe_start_voice_client(status_callback)

                                    if self.is_streamer and not stream_create_sent:
                                        stream_create_sent = True
                                        await ws.send(
                                            json.dumps(
                                                {
                                                    "op": 18,
                                                    "d": {
                                                        "type": "guild",
                                                        "guild_id": self.guild_id,
                                                        "channel_id": self.channel_id,
                                                        "preferred_region": None,
                                                    },
                                                }
                                            )
                                        )
                                        self._emit(
                                            status_callback,
                                            "STREAMING",
                                            "Đã gửi Op 18 STREAM_CREATE khởi tạo Go-Live!",
                                        )
                                    elif not self.is_streamer and not viewer_watch_started:
                                        viewer_watch_started = True
                                        self.viewer_watch_task = asyncio.create_task(
                                            self._viewer_watch_when_ready(ws, status_callback)
                                        )

                        elif t == "VOICE_SERVER_UPDATE":
                            if str(d.get("guild_id", self.guild_id)) == self.guild_id:
                                self.voice_endpoint = d.get("endpoint")
                                self.voice_token = d.get("token")
                                await self._maybe_start_voice_client(status_callback)

                        elif t == "STREAM_CREATE":
                            s_key = d.get("stream_key")
                            rtc_sid = d.get("rtc_server_id")
                            rtc_cid = d.get("rtc_channel_id") or self.channel_id
                            if s_key and rtc_sid:
                                if self.is_streamer:
                                    self.stream_key = s_key
                                    self.rtc_server_id = str(rtc_sid)
                                    self.rtc_channel_id = str(rtc_cid)
                                    self.shared_state["stream_key"] = s_key
                                    self.shared_state["rtc_server_id"] = self.rtc_server_id
                                    evt = self.shared_state.get("stream_ready_event")
                                    if evt is not None:
                                        evt.set()
                                    rewatch_cb = self.shared_state.get("viewer_rewatch_cb")
                                    if callable(rewatch_cb):
                                        rewatch_cb(False)
                                    self._emit(
                                        status_callback,
                                        "STREAM_CREATED",
                                        f"Đã nhận STREAM_CREATE (stream_key={s_key}, rtc_server_id={self.rtc_server_id}, rtc_channel_id={self.rtc_channel_id})",
                                    )
                                    await self._maybe_start_stream_client(status_callback)
                                elif s_key == self.stream_key or s_key == self.shared_state.get("stream_key"):
                                    self.stream_key = s_key
                                    self.rtc_server_id = str(rtc_sid)
                                    self.rtc_channel_id = str(rtc_cid)
                                    await self._maybe_start_stream_client(status_callback)

                        elif t == "STREAM_SERVER_UPDATE":
                            s_key = d.get("stream_key")
                            if s_key:
                                self.stream_key = s_key
                            self.stream_endpoint = d.get("endpoint")
                            self.stream_token = d.get("token")
                            await self._maybe_start_stream_client(status_callback)

                        elif t == "STREAM_UPDATE":
                            if self.is_streamer and d.get("stream_key") == self.stream_key:
                                viewers = d.get("viewer_ids") or []
                                paused = d.get("paused", False)
                                if viewers:
                                    self._emit(
                                        status_callback,
                                        "VIEWERS_CONFIRMED",
                                        f"✅ [XÁC NHẬN DISCORD] Đang có {len(viewers)} người xem stream ({viewers}) — Luồng đang được máy chủ Discord ghi nhận!",
                                    )
                                else:
                                    self._emit(
                                        status_callback,
                                        "NO_VIEWERS",
                                        "⚠️ [CẢNH BÁO] Discord báo hiện chưa có người xem trong stream (viewer_ids=[]).",
                                    )
                                    now = time.time()
                                    rewatch_cb = self.shared_state.get("viewer_rewatch_cb")
                                    if (now - self._last_rewatch_trigger_ts) >= 10.0 and callable(rewatch_cb):
                                        self._last_rewatch_trigger_ts = now
                                        self._emit(
                                            status_callback,
                                            "VIEWER_RESYNC",
                                            "🔄 Đang yêu cầu Viewer tự động kết nối lại đúng máy chủ stream mới...",
                                        )
                                        rewatch_cb(True)
                                if paused and _is_ws_open(ws):
                                    await self._send_unpause(status_callback)

                        elif op == 7:
                            break

                    if self.hb_task and not self.hb_task.done():
                        self.hb_task.cancel()
                    if self.stream_ping_task and not self.stream_ping_task.done():
                        self.stream_ping_task.cancel()
                    if self.viewer_watch_task and not self.viewer_watch_task.done():
                        self.viewer_watch_task.cancel()
                    await self._close_media_clients()

                    if max_duration and (time.time() - start_time) >= max_duration:
                        break

            except websockets.exceptions.ConnectionClosed as e:
                if self.is_streamer:
                    self.shared_state["rtc_server_id"] = None
                    evt = self.shared_state.get("stream_ready_event")
                    if evt is not None:
                        evt.clear()
                await self._close_media_clients()
                if e.code == 4004:
                    self._emit(
                        status_callback,
                        "AUTH_FAIL",
                        f"❌ [LỖI 4004] TOKEN CỦA {role_str.upper()} KHÔNG HỢP LỆ HOẶC ĐÃ HẾT HẠN!",
                    )
                    if not self.is_streamer:
                        self.running = False
                        break
                if self.running:
                    self._emit(
                        status_callback,
                        "WARN",
                        f"Mất kết nối Main Gateway ({e.code}). Tự động kết nối lại sau 5s...",
                    )
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                break
            except Exception as e:
                if self.is_streamer:
                    self.shared_state["rtc_server_id"] = None
                    evt = self.shared_state.get("stream_ready_event")
                    if evt is not None:
                        evt.clear()
                await self._close_media_clients()
                if self.running:
                    self._emit(status_callback, "WARN", f"Lỗi Main Gateway: {e}. Kết nối lại sau 5s...")
                await asyncio.sleep(5)

        await self.graceful_disconnect()

    async def _main_heartbeat_loop(self, ws):
        try:
            while self.running and _is_ws_open(ws):
                await asyncio.sleep(self.heartbeat_interval)
                if not self.running or not _is_ws_open(ws):
                    break
                await ws.send(json.dumps({"op": 1, "d": None}))
        except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
            pass
        except Exception:
            pass

    async def graceful_disconnect(self):
        """Thoát êm đẹp khỏi Stream, Voice Channel và Main Gateway."""
        self.running = False
        if not self.is_streamer:
            self.shared_state.pop("viewer_rewatch_cb", None)

        for task_attr in ("hb_task", "stream_ping_task", "viewer_watch_task"):
            task = getattr(self, task_attr, None)
            if task and not task.done():
                task.cancel()
            setattr(self, task_attr, None)

        await self._close_media_clients()

        if self.ws and _is_ws_open(self.ws):
            try:
                if self.stream_key:
                    await self.ws.send(json.dumps({"op": 19, "d": {"stream_key": self.stream_key}}))
                await self.ws.send(
                    json.dumps(
                        {
                            "op": 4,
                            "d": {
                                "guild_id": self.guild_id,
                                "channel_id": None,
                                "self_mute": True,
                                "self_deaf": True,
                            },
                        }
                    )
                )
                await asyncio.sleep(0.5)
                await self.ws.close(1000)
            except Exception:
                pass

    def stop(self):
        self.running = False


async def run_dual_headless_session(
    streamer_token: str,
    viewer_token: Optional[str],
    guild_id: str,
    channel_id: str,
    log_cb: Optional[Callable[[str], None]] = None,
    max_duration: Optional[int] = None,
):
    """Chạy đồng thời Streamer và Viewer trong cùng một phiên."""
    shared_state = {
        "stream_key": None,
        "stream_ready_event": asyncio.Event(),
    }

    streamer = HeadlessStreamBot(
        streamer_token,
        guild_id,
        channel_id,
        is_streamer=True,
        shared_state=shared_state,
    )
    viewer = None
    tasks = []

    def streamer_cb(st, msg):
        if log_cb:
            log_cb(f"[STREAMER] {msg}")

    tasks.append(asyncio.create_task(streamer.run(streamer_cb, max_duration=max_duration)))

    if viewer_token and viewer_token.strip():
        viewer = HeadlessStreamBot(
            viewer_token,
            guild_id,
            channel_id,
            is_streamer=False,
            shared_state=shared_state,
        )

        def viewer_cb(st, msg):
            if log_cb:
                log_cb(f"[VIEWER] {msg}")

        tasks.append(asyncio.create_task(viewer.run(viewer_cb, max_duration=max_duration)))

    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass
    finally:
        await streamer.graceful_disconnect()
        if viewer:
            await viewer.graceful_disconnect()
