#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
=============================================================================
⏱️ DISCORD STREAM TIME & BADGE TRACKER
=============================================================================
Quản lý lịch sử giờ stream, tính toán các cấp bậc huy hiệu Streaming và
dự đoán thời gian hoàn thành mục tiêu.
=============================================================================
"""

import os
import json
import time
from datetime import datetime, timedelta

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")

# Danh sách 10 mốc cấp bậc của Huy hiệu Streaming trên Discord
STREAMING_MILESTONES = [
    (1, "Tier 1: Newcomer (Khởi đầu - Mở khóa)", "🥉", "01h"),
    (5, "Tier 2: Fledgling (Tập sự)", "🥈", "05h"),
    (20, "Tier 3: Breakout (Bứt phá)", "🥇", "20h"),
    (75, "Tier 4: Standout (Nổi bật)", "💎", "75h"),
    (150, "Tier 5: Trendsetter (Dẫn dắt xu hướng)", "🔮", "150h"),
    (300, "Tier 6: Broadcaster (Phát thanh viên)", "⚔️", "300h"),
    (600, "Tier 7: Master Broadcaster (Bậc thầy Live)", "👑", "600h"),
    (1200, "Tier 8: Grandmaster (Đại hiệp Livestream)", "🪐", "1200h"),
    (2500, "Tier 9: Legendary Streamer (Huyền thoại)", "🌌", "2500h"),
    (5000, "Tier 10: Mythic Broadcaster (Cấp Tối Đa)", "🌟", "5000h")
]

def load_data():
    """Tải dữ liệu cấu hình và tổng số giờ từ file config.json"""
    default_data = {
        "total_farmed_seconds": 0,
        "manual_offset_hours": 0.0,  # Số giờ người dùng đã có sẵn trên Discord trước khi dùng tool
        "sessions": [],
        "last_updated": None,
        "settings": {
            "stream_title": "Discord Stream Target - 0% CPU",
            "sound_alert_on_milestone": True
        }
    }

    if not os.path.exists(DATA_FILE):
        save_data(default_data)
        return default_data

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Đảm bảo có đủ các trường
            for k, v in default_data.items():
                if k not in data:
                    data[k] = v
            return data
    except Exception:
        return default_data

def save_data(data):
    """Lưu dữ liệu cấu hình vào config.json"""
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Lỗi khi lưu dữ liệu: {e}")

def get_effective_hours(data=None):
    """Lấy tổng số giờ thực tế (giờ đã có + giờ đã cày qua tool)"""
    if data is None:
        data = load_data()
    farmed_hours = data.get("total_farmed_seconds", 0) / 3600.0
    offset_hours = float(data.get("manual_offset_hours", 0.0))
    return farmed_hours + offset_hours

def get_milestone_info(hours):
    """
    Trả về thông tin chi tiết về cấp bậc hiện tại và mốc tiếp theo
    """
    current_tier_name = "Chưa có huy hiệu (< 1 giờ)"
    current_icon = "⚪"
    current_milestone_hours = 0
    next_milestone_hours = STREAMING_MILESTONES[0][0]
    next_tier_name = STREAMING_MILESTONES[0][1]
    next_icon = STREAMING_MILESTONES[0][2]

    for m_hours, m_name, m_icon, m_tag in STREAMING_MILESTONES:
        if hours >= m_hours:
            current_tier_name = m_name
            current_icon = m_icon
            current_milestone_hours = m_hours
        else:
            next_milestone_hours = m_hours
            next_tier_name = m_name
            next_icon = m_icon
            break
    else:
        # Đã đạt cấp tối đa
        next_milestone_hours = 5000
        next_tier_name = "Đã đạt cấp tối đa (Tier 10 - Mythic)"
        next_icon = "🌟"

    return {
        "current_hours": hours,
        "current_tier": current_tier_name,
        "current_icon": current_icon,
        "current_milestone_hours": current_milestone_hours,
        "next_tier": next_tier_name,
        "next_icon": next_icon,
        "next_milestone_hours": next_milestone_hours,
        "remaining_hours": max(0.0, next_milestone_hours - hours)
    }

def record_session(duration_seconds):
    """Ghi nhận một phiên stream vừa hoàn thành"""
    if duration_seconds < 10:
        return # Bỏ qua các phiên quá ngắn (< 10 giây)

    data = load_data()
    data["total_farmed_seconds"] = data.get("total_farmed_seconds", 0) + int(duration_seconds)
    
    session_info = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration_seconds": int(duration_seconds),
        "duration_formatted": str(timedelta(seconds=int(duration_seconds))),
        "hours": round(duration_seconds / 3600.0, 3)
    }
    
    sessions = data.get("sessions", [])
    sessions.append(session_info)
    # Chỉ lưu tối đa 50 phiên gần nhất
    data["sessions"] = sessions[-50:]
    data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    save_data(data)
    return session_info

def render_progress_bar(current, target, width=24):
    """Vẽ thanh tiến trình ASCII phần trăm"""
    if target <= 0:
        pct = 1.0
    else:
        pct = min(1.0, max(0.0, current / target))
    filled = int(width * pct)
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {int(pct * 100)}%"
