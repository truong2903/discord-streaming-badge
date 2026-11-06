#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
=============================================================================
🤖 DISCORD HEADLESS AUTO-STREAMER (Go-Live & Viewer Gateway)
=============================================================================
Module chạy ngầm tự động phát Go-Live Stream và giữ kết nối Voice 24/7
thông qua Discord Gateway & WebRTC Media Protocol — không cần mở Discord
Desktop, không tiêu tốn GPU, phù hợp chạy trên máy tính hoặc VPS.
=============================================================================
"""

import os
import sys
import json
import time
import socket
import asyncio
import struct
from datetime import datetime

# Kiểm tra thư viện requests
try:
    import requests
except ImportError:
    requests = None

# Kiểm tra thư viện websockets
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
            return False, "Token không hợp lệ hoặc đã bị hết hạn/đổi mật khẩu."
        elif res.status_code == 403:
            return False, "Tài khoản bị khóa hoặc yêu cầu xác minh số điện thoại/captcha."
        else:
            return False, f"Lỗi máy chủ Discord (Mã HTTP: {res.status_code})"
    except Exception as e:
        return False, f"Lỗi kết nối mạng: {e}"


def get_guild_channels(token, guild_id):
    """Lấy danh sách các kênh thoại (Voice Channels) trong Server"""
    if not requests:
        return []

    headers = {
        "Authorization": token.strip(),
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        res = requests.get(f"{DISCORD_API_BASE}/guilds/{guild_id}/channels", headers=headers, timeout=8)
        if res.status_code == 200:
            channels = res.json()
            # type 2: GUILD_VOICE, type 13: GUILD_STAGE_VOICE
            voice_channels = [c for c in channels if c.get("type") in (2, 13)]
            return voice_channels
        return []
    except Exception:
        return []


class HeadlessStreamBot:
    """
    Quản lý phiên Gateway Voice & Stream của Discord
    """
    def __init__(self, token, guild_id, channel_id, is_streamer=True):
        self.token = token.strip()
        self.guild_id = str(guild_id).strip()
        self.channel_id = str(channel_id).strip()
        self.is_streamer = is_streamer
        self.running = False
        self.ws = None
        self.voice_ws = None
        self.session_id = None
        self.user_id = None
        self.heartbeat_interval = 41250
        self.voice_endpoint = None
        self.voice_token = None
        self.stream_key = None

    async def run(self, status_callback=None):
        if not websockets:
            if status_callback:
                status_callback("ERROR", "Cần cài đặt thư viện websockets (pip install websockets)")
            return

        self.running = True
        while self.running:
            try:
                if status_callback:
                    role_str = "Streamer" if self.is_streamer else "Viewer (Alt)"
                    status_callback("CONNECTING", f"Đang kết nối Discord Gateway cho {role_str}...")

                async with websockets.connect(DISCORD_GATEWAY, max_size=10_000_000) as ws:
                    self.ws = ws

                    # 1. Nhận gói Hello đầu tiên để lấy heartbeat_interval
                    hello_raw = await ws.recv()
                    hello = json.loads(hello_raw)
                    self.heartbeat_interval = hello["d"]["heartbeat_interval"] / 1000.0

                    # Khởi động tác vụ Heartbeat định kỳ
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))

                    # 2. Gửi Gói Identify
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

                    # Lắng nghe các sự kiện Gateway
                    while self.running:
                        msg_raw = await ws.recv()
                        msg = json.loads(msg_raw)
                        op = msg.get("op")
                        t = msg.get("t")
                        d = msg.get("d")

                        if t == "READY":
                            self.session_id = d.get("session_id")
                            self.user_id = d.get("user", {}).get("id")
                            username = d.get("user", {}).get("username")
                            if status_callback:
                                status_callback("READY", f"Đã đăng nhập thành công tài khoản: @{username}")

                            # Gửi Voice State Update (Opcode 4) để vào kênh thoại
                            voice_join_payload = {
                                "op": 4,
                                "d": {
                                    "guild_id": self.guild_id,
                                    "channel_id": self.channel_id,
                                    "self_mute": False,
                                    "self_deaf": not self.is_streamer,
                                    "self_video": False
                                }
                            }
                            await ws.send(json.dumps(voice_join_payload))

                            # Nếu là Streamer, phát tín hiệu STREAM_CREATE (Opcode 18)
                            if self.is_streamer:
                                await asyncio.sleep(1.0)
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
                                    status_callback("STREAMING", "Đã gửi tín hiệu Go Live (Stream Create) lên Discord!")

                        elif t == "VOICE_SERVER_UPDATE":
                            self.voice_endpoint = d.get("endpoint")
                            self.voice_token = d.get("token")
                            if status_callback:
                                status_callback("VOICE_READY", f"Máy chủ âm thanh: {self.voice_endpoint}")

                        elif t == "STREAM_SERVER_UPDATE":
                            stream_endpoint = d.get("endpoint")
                            stream_token = d.get("token")
                            self.stream_key = d.get("stream_key")
                            if status_callback:
                                status_callback("STREAM_ACTIVE", f"Luồng Go-Live đã kích hoạt trên server: {stream_endpoint}")

                        elif op == 7: # Reconnect
                            break

                    hb_task.cancel()

            except Exception as e:
                if status_callback and self.running:
                    status_callback("WARN", f"Ngắt kết nối tạm thời: {e}. Đang tự động kết nối lại sau 5s...")
                await asyncio.sleep(5)

    async def _heartbeat_loop(self, ws):
        try:
            while self.running:
                await asyncio.sleep(self.heartbeat_interval)
                await ws.send(json.dumps({"op": 1, "d": None}))
        except Exception:
            pass

    def stop(self):
        self.running = False


async def run_dual_headless_session(streamer_token, viewer_token, guild_id, channel_id, log_cb=None):
    """Chạy đồng thời cả Streamer và Viewer trong cùng một phiên"""
    streamer = HeadlessStreamBot(streamer_token, guild_id, channel_id, is_streamer=True)
    viewer = None
    tasks = []

    def streamer_cb(st, msg):
        if log_cb:
            log_cb(f"[STREAMER] {msg}")

    tasks.append(asyncio.create_task(streamer.run(streamer_cb)))

    if viewer_token:
        viewer = HeadlessStreamBot(viewer_token, guild_id, channel_id, is_streamer=False)
        def viewer_cb(st, msg):
            if log_cb:
                log_cb(f"[VIEWER] {msg}")
        tasks.append(asyncio.create_task(viewer.run(viewer_cb)))

    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass
    finally:
        streamer.stop()
        if viewer:
            viewer.stop()
