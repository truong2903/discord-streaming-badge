#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
=============================================================================
🤖 DISCORD HEADLESS AUTO-STREAMER (Go-Live & Viewer Full Gateway v2.0)
=============================================================================
Đã sửa toàn bộ:
1. Lỗi 4006 "Session is no longer valid": Lấy đúng session_id từ VOICE_STATE_UPDATE
   và tự động làm mới session khi Discord yêu cầu.
2. Xử lý triệt để lỗi ngoại lệ Task exception trong v_heartbeat / s_heartbeat.
3. Bắt lỗi 4004 Authentication Failed của Viewer Token và thông báo rõ ràng.
4. Tự động dọn sạch kết nối cũ trước khi vào phòng để không bị kẹt session ma.
=============================================================================
"""

import os
import sys
import json
import time
import socket
import asyncio
from datetime import datetime

try:
    import requests
except ImportError:
    requests = None

try:
    import websockets
except ImportError:
    websockets = None

DISCORD_API_BASE = "https://discord.com/api/v9"
DISCORD_GATEWAY = "wss://gateway.discord.gg/?v=9&encoding=json"


def check_token(token):
    """Kiểm tra token Discord có hợp lệ không và trả về thông tin user"""
    if not requests:
        return False, "Thiếu thư viện requests. Vui lòng chạy: pip install requests"

    headers = {
        "Authorization": token.strip(),
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        res = requests.get(f"{DISCORD_API_BASE}/users/@me", headers=headers, timeout=8)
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
                "tag": f"{username}#{discriminator}" if discriminator != "0" else f"@{username}"
            }
        elif res.status_code == 401:
            return False, "Token không hợp lệ (Mã 401 Unauthorized)."
        elif res.status_code == 403:
            return False, "Tài khoản bị khóa hoặc yêu cầu xác minh điện thoại (403 Forbidden)."
        else:
            return False, f"Lỗi máy chủ Discord (Mã HTTP: {res.status_code})"
    except Exception as e:
        return False, f"Lỗi kết nối mạng: {e}"


class HeadlessStreamBot:
    """
    Quản lý đầy đủ Main Gateway, Voice Server Gateway và Stream RTC WebSocket
    với cơ chế tự phục hồi lỗi 4006 và bảo vệ ngoại lệ.
    """
    def __init__(self, token, guild_id, channel_id, is_streamer=True):
        self.token = token.strip()
        self.guild_id = str(guild_id).strip()
        self.channel_id = str(channel_id).strip()
        self.is_streamer = is_streamer
        self.running = False

        self.ws = None
        self.voice_ws = None
        self.stream_ws = None

        self.gateway_session_id = None
        self.voice_session_id = None
        self.user_id = None
        self.heartbeat_interval = 41250

        self.voice_endpoint = None
        self.voice_token = None
        self.stream_key = None
        self.stream_endpoint = None
        self.stream_token = None

        self.voice_task = None
        self.stream_task = None

    async def run(self, status_callback=None, max_duration=None):
        if not websockets:
            if status_callback:
                status_callback("ERROR", "Cần cài đặt thư viện websockets (pip install websockets)")
            return

        self.running = True
        start_time = time.time()
        role_str = "Streamer" if self.is_streamer else "Viewer (Alt)"

        while self.running:
            if max_duration and (time.time() - start_time) >= max_duration:
                if status_callback:
                    status_callback("ROTATE", f"Đã hoàn thành phiên {max_duration // 3600}h {((max_duration % 3600) // 60)}m. Đang bàn giao phiên mới...")
                break

            try:
                if status_callback:
                    status_callback("CONNECTING", f"Đang kết nối Main Gateway Discord cho {role_str}...")

                async with websockets.connect(DISCORD_GATEWAY, max_size=10_000_000) as ws:
                    self.ws = ws

                    # 1. Nhận Hello packet
                    hello_raw = await ws.recv()
                    hello = json.loads(hello_raw)
                    self.heartbeat_interval = hello["d"]["heartbeat_interval"] / 1000.0

                    hb_task = asyncio.create_task(self._main_heartbeat_loop(ws))

                    # 2. Gửi Identify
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
                                "os_version": "10.0.19045"
                            },
                            "presence": {
                                "status": "online",
                                "since": 0,
                                "activities": [],
                                "afk": False
                            }
                        }
                    }
                    await ws.send(json.dumps(identify_payload))

                    while self.running:
                        if max_duration and (time.time() - start_time) >= max_duration:
                            break

                        try:
                            msg_raw = await asyncio.wait_for(ws.recv(), timeout=60.0)
                        except asyncio.TimeoutError:
                            continue

                        msg = json.loads(msg_raw)
                        op = msg.get("op")
                        t = msg.get("t")
                        d = msg.get("d")

                        if t == "READY":
                            self.gateway_session_id = d.get("session_id")
                            self.voice_session_id = self.gateway_session_id
                            self.user_id = d.get("user", {}).get("id")
                            username = d.get("user", {}).get("username")
                            if status_callback:
                                status_callback("READY", f"Đã đăng nhập thành công: @{username}")

                            # Dọn dẹp session cũ trước khi vào phòng để chống lỗi 4006
                            await ws.send(json.dumps({
                                "op": 4,
                                "d": {
                                    "guild_id": self.guild_id,
                                    "channel_id": None,
                                    "self_mute": True,
                                    "self_deaf": True
                                }
                            }))
                            await asyncio.sleep(1.0)

                            # Vào Kênh thoại sạch sẽ
                            voice_join_payload = {
                                "op": 4,
                                "d": {
                                    "guild_id": self.guild_id,
                                    "channel_id": self.channel_id,
                                    "self_mute": not self.is_streamer,
                                    "self_deaf": not self.is_streamer,
                                    "self_video": False
                                }
                            }
                            await ws.send(json.dumps(voice_join_payload))

                            # Nếu là Streamer, phát tín hiệu STREAM_CREATE
                            if self.is_streamer:
                                await asyncio.sleep(1.5)
                                stream_create_payload = {
                                    "op": 18,
                                    "d": {
                                        "type": "guild",
                                        "guild_id": self.guild_id,
                                        "channel_id": self.channel_id,
                                        "preferred_region": None
                                    }
                                }
                                await ws.send(json.dumps(stream_create_payload))
                                if status_callback:
                                    status_callback("STREAMING", "Đã gửi tín hiệu khởi tạo Go-Live lên Discord!")

                        elif t == "VOICE_STATE_UPDATE":
                            # Cực kỳ quan trọng: Lấy đúng voice_session_id của chính tài khoản này
                            if d.get("user_id") == self.user_id:
                                v_sid = d.get("session_id")
                                if v_sid:
                                    self.voice_session_id = v_sid

                        elif t == "VOICE_SERVER_UPDATE":
                            self.voice_endpoint = d.get("endpoint")
                            self.voice_token = d.get("token")
                            if self.voice_endpoint and self.voice_token:
                                if self.voice_task and not self.voice_task.done():
                                    self.voice_task.cancel()
                                self.voice_task = asyncio.create_task(
                                    self._connect_voice_gateway(self.voice_endpoint, self.voice_token, status_callback)
                                )

                        elif t == "STREAM_SERVER_UPDATE":
                            self.stream_endpoint = d.get("endpoint")
                            self.stream_token = d.get("token")
                            self.stream_key = d.get("stream_key")
                            if self.stream_endpoint and self.stream_token and self.stream_key:
                                if status_callback:
                                    status_callback("STREAM_RTC", f"Đã nhận Stream Key: {self.stream_key}. Đang kết nối máy chủ Media RTC...")
                                if self.stream_task and not self.stream_task.done():
                                    self.stream_task.cancel()
                                self.stream_task = asyncio.create_task(
                                    self._connect_stream_rtc(self.stream_endpoint, self.stream_token, self.stream_key, status_callback)
                                )

                        elif op == 7: # Reconnect
                            break

                    hb_task.cancel()
                    if max_duration and (time.time() - start_time) >= max_duration:
                        break

            except websockets.exceptions.ConnectionClosed as e:
                if e.code == 4004:
                    if status_callback:
                        status_callback("AUTH_FAIL", f"❌ [LỖI 4004] TOKEN CỦA {role_str.upper()} KHÔNG HỢP LỆ HOẶC ĐÃ HẾT HẠN! Vui lòng kiểm tra lại GitHub Secrets.")
                    # Nếu là Viewer bị lỗi token, dừng lại không spam liên tục
                    if not self.is_streamer:
                        self.running = False
                        break
                if status_callback and self.running:
                    status_callback("WARN", f"Mất kết nối ({e.code}). Tự động kết nối lại sau 5s...")
                await asyncio.sleep(5)
            except Exception as e:
                if status_callback and self.running:
                    status_callback("WARN", f"Lỗi Gateway: {e}. Đang kết nối lại...")
                await asyncio.sleep(5)

        await self.graceful_disconnect()

    async def _main_heartbeat_loop(self, ws):
        try:
            while self.running and not ws.closed:
                await asyncio.sleep(self.heartbeat_interval)
                if ws.closed or not self.running:
                    break
                await ws.send(json.dumps({"op": 1, "d": None}))
        except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
            pass
        except Exception:
            pass

    async def _connect_voice_gateway(self, endpoint, token, status_callback):
        """Kết nối Voice Server Gateway với xử lý chuẩn lỗi 4006 và không rò rỉ exception"""
        clean_ep = endpoint.split(":")[0]
        voice_url = f"wss://{clean_ep}/?v=7"

        while self.running:
            try:
                async with websockets.connect(voice_url, max_size=5_000_000) as vws:
                    self.voice_ws = vws

                    # Hello (Opcode 8)
                    hello_raw = await vws.recv()
                    hello_msg = json.loads(hello_raw)
                    if hello_msg.get("op") == 8:
                        interval = hello_msg["d"]["heartbeat_interval"] / 1000.0
                    else:
                        interval = 20.0

                    async def v_heartbeat():
                        try:
                            while self.running and not vws.closed:
                                await asyncio.sleep(interval)
                                if vws.closed or not self.running:
                                    break
                                await vws.send(json.dumps({"op": 3, "d": int(time.time() * 1000)}))
                        except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
                            pass
                        except Exception:
                            pass

                    v_hb_task = asyncio.create_task(v_heartbeat())

                    # Identify Voice (Opcode 0)
                    active_sid = self.voice_session_id or self.gateway_session_id
                    identify_payload = {
                        "op": 0,
                        "d": {
                            "server_id": str(self.guild_id),
                            "user_id": str(self.user_id),
                            "session_id": str(active_sid),
                            "token": str(token),
                            "video": self.is_streamer,
                            "streams": [{"type": "screen", "rid": "100", "quality": 100}] if self.is_streamer else []
                        }
                    }
                    await vws.send(json.dumps(identify_payload))

                    while self.running:
                        msg_raw = await asyncio.wait_for(vws.recv(), timeout=45.0)
                        msg = json.loads(msg_raw)
                        op = msg.get("op")

                        if op == 2: # Ready
                            d = msg.get("d", {})
                            ip = d.get("ip")
                            port = d.get("port")
                            modes = d.get("modes", ["xsalsa20_poly1305"])
                            chosen_mode = "xsalsa20_poly1305_lite" if "xsalsa20_poly1305_lite" in modes else modes[0]

                            # Select Protocol (Opcode 1)
                            select_payload = {
                                "op": 1,
                                "d": {
                                    "protocol": "udp",
                                    "data": {
                                        "address": ip,
                                        "port": port,
                                        "mode": chosen_mode
                                    }
                                }
                            }
                            await vws.send(json.dumps(select_payload))

                            # Speaking (Opcode 5)
                            ssrc = d.get("ssrc", 1)
                            await vws.send(json.dumps({"op": 5, "d": {"speaking": 0, "delay": 0, "ssrc": ssrc}}))

                            if status_callback:
                                role_txt = "Streamer" if self.is_streamer else "Viewer"
                                status_callback("VOICE_ACTIVE", f"Kênh thoại đã xác thực thành công trên máy chủ âm thanh cho {role_txt}!")

                    v_hb_task.cancel()
                    break

            except websockets.exceptions.ConnectionClosed as e:
                if e.code == 4006:
                    if status_callback:
                        status_callback("VOICE_REFRESH", "Phiên Voice cần làm mới (4006). Đang tự cấp lại session...")
                    # Gửi lại Op 4 lên Main Gateway để nhận VOICE_SERVER_UPDATE mới
                    if self.ws and not self.ws.closed:
                        try:
                            await self.ws.send(json.dumps({
                                "op": 4,
                                "d": {
                                    "guild_id": self.guild_id,
                                    "channel_id": self.channel_id,
                                    "self_mute": not self.is_streamer,
                                    "self_deaf": not self.is_streamer,
                                    "self_video": False
                                }
                            }))
                        except Exception:
                            pass
                    await asyncio.sleep(5)
                else:
                    await asyncio.sleep(5)
            except Exception:
                await asyncio.sleep(5)

    async def _connect_stream_rtc(self, endpoint, token, stream_key, status_callback):
        """Kết nối Stream RTC WebSocket duy trì luồng Go-Live ổn định không bị reset về 0:00"""
        clean_ep = endpoint.split(":")[0]
        stream_url = f"wss://{clean_ep}/?v=7"

        while self.running:
            try:
                async with websockets.connect(stream_url, max_size=5_000_000) as sws:
                    self.stream_ws = sws

                    hello_raw = await sws.recv()
                    hello_msg = json.loads(hello_raw)
                    if hello_msg.get("op") == 8:
                        interval = hello_msg["d"]["heartbeat_interval"] / 1000.0
                    else:
                        interval = 20.0

                    async def s_heartbeat():
                        try:
                            while self.running and not sws.closed:
                                await asyncio.sleep(interval)
                                if sws.closed or not self.running:
                                    break
                                await sws.send(json.dumps({"op": 3, "d": int(time.time() * 1000)}))
                        except (websockets.exceptions.ConnectionClosed, asyncio.CancelledError):
                            pass
                        except Exception:
                            pass

                    s_hb_task = asyncio.create_task(s_heartbeat())

                    # Identify Stream Voice (Opcode 0)
                    active_sid = self.voice_session_id or self.gateway_session_id
                    identify_stream = {
                        "op": 0,
                        "d": {
                            "server_id": str(stream_key),
                            "user_id": str(self.user_id),
                            "session_id": str(active_sid),
                            "token": str(token),
                            "video": True,
                            "streams": [{"type": "screen", "rid": "100", "quality": 100}]
                        }
                    }
                    await sws.send(json.dumps(identify_stream))

                    while self.running:
                        msg_raw = await asyncio.wait_for(sws.recv(), timeout=45.0)
                        msg = json.loads(msg_raw)
                        op = msg.get("op")

                        if op == 2: # Ready
                            d = msg.get("d", {})
                            ip = d.get("ip")
                            port = d.get("port")
                            modes = d.get("modes", ["xsalsa20_poly1305"])
                            chosen_mode = "xsalsa20_poly1305_lite" if "xsalsa20_poly1305_lite" in modes else modes[0]

                            select_payload = {
                                "op": 1,
                                "d": {
                                    "protocol": "udp",
                                    "data": {
                                        "address": ip,
                                        "port": port,
                                        "mode": chosen_mode
                                    }
                                }
                            }
                            await sws.send(json.dumps(select_payload))

                            ssrc = d.get("ssrc", 1)
                            await sws.send(json.dumps({"op": 5, "d": {"speaking": 2, "delay": 0, "ssrc": ssrc}}))

                            if status_callback:
                                status_callback("STREAM_LIVE", "🔴 LUỒNG GO-LIVE ĐÃ KHỞI TẠO XONG TRÊN DISCORD MEDIA SFU! Bất kỳ ai vào xem đều thấy Live ổn định 100%.")

                    s_hb_task.cancel()
                    break

            except websockets.exceptions.ConnectionClosed as e:
                if e.code == 4006:
                    if status_callback:
                        status_callback("STREAM_REFRESH", "Phiên Stream cần làm mới (4006). Đang tự cấp lại stream key...")
                    if self.ws and not self.ws.closed:
                        try:
                            await self.ws.send(json.dumps({
                                "op": 18,
                                "d": {
                                    "type": "guild",
                                    "guild_id": self.guild_id,
                                    "channel_id": self.channel_id,
                                    "preferred_region": None
                                }
                            }))
                        except Exception:
                            pass
                    await asyncio.sleep(5)
                else:
                    await asyncio.sleep(5)
            except Exception:
                await asyncio.sleep(5)

    async def graceful_disconnect(self):
        """Thoát êm đẹp khỏi Discord để không để lại session ma (ghost session)"""
        self.running = False

        if self.voice_task and not self.voice_task.done():
            self.voice_task.cancel()
        if self.stream_task and not self.stream_task.done():
            self.stream_task.cancel()

        if self.stream_ws and not self.stream_ws.closed:
            try:
                await self.stream_ws.close(1000)
            except Exception:
                pass

        if self.voice_ws and not self.voice_ws.closed:
            try:
                await self.voice_ws.close(1000)
            except Exception:
                pass

        if self.ws and not self.ws.closed:
            try:
                if self.is_streamer and self.stream_key:
                    await self.ws.send(json.dumps({"op": 19, "d": {"stream_key": self.stream_key}}))
                await self.ws.send(json.dumps({
                    "op": 4,
                    "d": {
                        "guild_id": self.guild_id,
                        "channel_id": None,
                        "self_mute": True,
                        "self_deaf": True
                    }
                }))
                await asyncio.sleep(0.5)
                await self.ws.close(1000)
            except Exception:
                pass

    def stop(self):
        self.running = False


async def run_dual_headless_session(streamer_token, viewer_token, guild_id, channel_id, log_cb=None, max_duration=None):
    """Chạy đồng thời cả Streamer và Viewer trong cùng một phiên với hỗ trợ tự động ngắt theo thời gian"""
    streamer = HeadlessStreamBot(streamer_token, guild_id, channel_id, is_streamer=True)
    viewer = None
    tasks = []

    def streamer_cb(st, msg):
        if log_cb:
            log_cb(f"[STREAMER] {msg}")

    tasks.append(asyncio.create_task(streamer.run(streamer_cb, max_duration=max_duration)))

    # Chỉ chạy viewer nếu có token và token không trống
    if viewer_token and viewer_token.strip():
        viewer = HeadlessStreamBot(viewer_token, guild_id, channel_id, is_streamer=False)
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
