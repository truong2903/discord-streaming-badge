#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
=============================================================================
🔴 DISCORD STREAMING BADGE FARMER PRO
=============================================================================
Công cụ hỗ trợ cày giờ chia sẻ màn hình (Go Live / Screen Share) để mở khóa
và nâng cấp huy hiệu "Streaming" trên Discord — 100% An toàn, 0.00% CPU.
=============================================================================
"""

import os
import sys
import time
import json
import subprocess
import webbrowser
from datetime import timedelta, datetime

# Đảm bảo UTF-8 và ANSI màu sắc đầy đủ trên Windows Console
if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    os.system("")  # Kích hoạt ANSI trên CMD / PowerShell Windows


# ANSI Color Codes
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BOLD = '\033[1m'
    DIM = '\033[2m'
    MAGENTA = '\033[35m'
    RESET = '\033[0m'


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE_DIR, "src")
BIN_DIR = os.path.join(BASE_DIR, "bin")
EXE_PATH = os.path.join(BIN_DIR, "stream_screen.exe")
TEMPLATE_CS = os.path.join(SRC_DIR, "stream_window.cs")
INDEX_HTML = os.path.join(BASE_DIR, "index.html")

# Thêm đường dẫn src vào module path
sys.path.insert(0, SRC_DIR)
import tracker


def find_csc():
    """Tìm trình biên dịch csc.exe của Microsoft .NET Framework trên Windows"""
    candidates = [
        r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
        r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe",
        r"C:\Windows\Microsoft.NET\Framework64\v3.5\csc.exe",
        r"C:\Windows\Microsoft.NET\Framework\v3.5\csc.exe"
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def ensure_compiled():
    """Tự động biên dịch stream_screen.exe nếu chưa có"""
    os.makedirs(BIN_DIR, exist_ok=True)
    if os.path.exists(EXE_PATH):
        return True

    csc_path = find_csc()
    if not csc_path:
        print(f"{Colors.RED}[LỖI]{Colors.RESET} Không tìm thấy trình biên dịch csc.exe của Windows .NET!")
        return False

    print(f"{Colors.CYAN}[INFO]{Colors.RESET} Đang biên dịch nhân cửa sổ stream siêu nhẹ 0.00% CPU...")
    cmd = [
        csc_path,
        "/nologo",
        "/target:winexe",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
        f"/out:{EXE_PATH}",
        TEMPLATE_CS
    ]

    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and os.path.exists(EXE_PATH):
            print(f"{Colors.GREEN}[THÀNH CÔNG]{Colors.RESET} Đã biên dịch xong nhân stream: {EXE_PATH}")
            return True
        else:
            print(f"{Colors.RED}[LỖI BIÊN DỊCH]{Colors.RESET} {res.stderr}")
            return False
    except Exception as e:
        print(f"{Colors.RED}[LỖI]{Colors.RESET} {e}")
        return False


def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')


def print_banner():
    clear_screen()
    print(f"""{Colors.RED}{Colors.BOLD}
╔══════════════════════════════════════════════════════════════════╗
║              🔴 DISCORD STREAMING BADGE FARMER PRO               ║
║    Cày Giờ Chia Sẻ Màn Hình / Go Live - Mở Khóa 10 Cấp Huy Hiệu  ║
║          An Toàn 100% • 0.00% CPU • Không Chiếm Băng Thông       ║
╚══════════════════════════════════════════════════════════════════╝{Colors.RESET}""")


def display_status_card():
    """Hiển thị bảng tóm tắt tiến trình huy hiệu hiện tại"""
    data = tracker.load_data()
    total_hours = tracker.get_effective_hours(data)
    info = tracker.get_milestone_info(total_hours)
    progress_bar = tracker.render_progress_bar(total_hours, info["next_milestone_hours"])

    print(f"\n{Colors.BOLD}┌── 📊 TIẾN TRÌNH HUY HIỆU STREAMING HIỆN TẠI ───────────────────────┐{Colors.RESET}")
    print(f"│  {Colors.CYAN}Tổng thời gian đã tích lũy:{Colors.RESET} {Colors.BOLD}{total_hours:.2f} giờ{Colors.RESET}")
    print(f"│  {Colors.YELLOW}Cấp bậc hiện tại:{Colors.RESET}           {info['current_icon']} {Colors.BOLD}{info['current_tier']}{Colors.RESET}")
    print(f"│  {Colors.BLUE}Mục tiêu tiếp theo:{Colors.RESET}         {info['next_icon']} {Colors.BOLD}{info['next_tier']}{Colors.RESET} (Cần {info['next_milestone_hours']}h)")
    print(f"│  {Colors.MAGENTA}Thời gian còn thiếu:{Colors.RESET}        {Colors.BOLD}{info['remaining_hours']:.2f} giờ{Colors.RESET}")
    print(f"│  {Colors.GREEN}Tiến độ hoàn thành:{Colors.RESET}         {progress_bar}")
    print(f"{Colors.BOLD}└──────────────────────────────────────────────────────────────────┘{Colors.RESET}")


def run_virtual_stream_mode():
    """Chế độ 1: Bật cửa sổ giả lập siêu nhẹ 0% CPU và đếm giờ thời gian thực"""
    if not ensure_compiled():
        input(f"\n{Colors.RED}Bấm Enter để quay lại menu...{Colors.RESET}")
        return

    data = tracker.load_data()
    title = data.get("settings", {}).get("stream_title", "Discord Stream Target - 0% CPU")

    print(f"\n{Colors.CYAN}[1/3]{Colors.RESET} Đang khởi động cửa sổ Stream Target...")
    try:
        proc = subprocess.Popen([EXE_PATH, title])
    except Exception as e:
        print(f"{Colors.RED}Không thể khởi động file thực thi: {e}{Colors.RESET}")
        input("\nBấm Enter để quay lại...")
        return

    print(f"{Colors.GREEN}[2/3]{Colors.RESET} Cửa sổ Stream Target đã hiển thị!")
    print(f"{Colors.YELLOW}[3/3]{Colors.RESET} HƯỚNG DẪN 3 BƯỚC BẮT ĐẦU:")
    print(f"  👉 1. Mở Discord Desktop > Vào một Kênh thoại (Voice Channel) hoặc Cuộc gọi riêng.")
    print(f"  👉 2. Bấm nút {Colors.BOLD}'Share Your Screen'{Colors.RESET} > Chọn Cửa sổ {Colors.BOLD}'{title}'{Colors.RESET}.")
    print(f"  👉 3. {Colors.RED}{Colors.BOLD}QUAN TRỌNG:{Colors.RESET} Đảm bảo có ít nhất {Colors.BOLD}1 người xem{Colors.RESET} (Tài khoản phụ/Bạn bè) trong phòng thoại!")

    print(f"\n{Colors.DIM}Bấm Enter khi bạn đã bắt đầu Stream trên Discord để bắt đầu tính giờ...{Colors.RESET}")
    input()

    start_time = time.time()
    last_tier_announced = None

    print_banner()
    print(f"\n{Colors.GREEN}{Colors.BOLD}🚀 ĐANG THEO DÕI PHIÊN STREAMING! DISCORD ĐANG GHI NHẬN...{Colors.RESET}")
    print(f"{Colors.DIM}Bấm [Ctrl + C] bất kỳ lúc nào để dừng stream và lưu tiến trình an toàn.{Colors.RESET}\n")

    try:
        while True:
            now = time.time()
            session_seconds = int(now - start_time)
            session_hours = session_seconds / 3600.0

            total_hours = tracker.get_effective_hours(data) + session_hours
            info = tracker.get_milestone_info(total_hours)
            progress_bar = tracker.render_progress_bar(total_hours, info["next_milestone_hours"])

            # Kiểm tra xem có đạt mốc mới không
            if info["current_tier"] != last_tier_announced and last_tier_announced is not None:
                print(f"\a\n{Colors.GREEN}{Colors.BOLD}🎉 CHÚC MỪNG! BẠN VỪA LÊN CẤP MỚI: {info['current_icon']} {info['current_tier']}!{Colors.RESET}\n")
            last_tier_announced = info["current_tier"]

            time_str = str(timedelta(seconds=session_seconds))
            status_line = (
                f"\r{Colors.RED}🔴 LIVE{Colors.RESET} "
                f"Phiên này: {Colors.BOLD}{time_str}{Colors.RESET} | "
                f"Tổng: {Colors.BOLD}{total_hours:.2f}h{Colors.RESET} | "
                f"{info['current_icon']} {info['current_tier'][:20]} | "
                f"{progress_bar} "
            )
            sys.stdout.write(status_line)
            sys.stdout.flush()
            time.sleep(1)

    except KeyboardInterrupt:
        print(f"\n\n{Colors.YELLOW}[ĐÃ DỪNG]{Colors.RESET} Đang đóng phiên và lưu dữ liệu...")
    finally:
        # Tắt tiến trình cửa sổ giả lập
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

        elapsed = time.time() - start_time
        if elapsed >= 10:
            rec = tracker.record_session(elapsed)
            print(f"{Colors.GREEN}✔ Đã lưu thành công: +{rec['hours']} giờ vào lịch sử!{Colors.RESET}")
        else:
            print(f"{Colors.DIM}Phiên stream quá ngắn (< 10s), không lưu vào lịch sử.{Colors.RESET}")

        input(f"\n{Colors.CYAN}Bấm Enter để quay lại menu chính...{Colors.RESET}")


def show_viewer_helper_guide():
    """Hiển thị hướng dẫn và đoạn mã tài khoản phụ (Viewer Helper)"""
    clear_screen()
    print_banner()
    print(f"""\n{Colors.YELLOW}{Colors.BOLD}👥 HƯỚNG DẪN TREO TÀI KHOẢN PHỤ (ALT ACCOUNT VIEWER){Colors.RESET}
──────────────────────────────────────────────────────────────────
{Colors.RED}{Colors.BOLD}Tại sao cần tài khoản phụ?{Colors.RESET}
Discord quy định: {Colors.BOLD}Stream trong phòng trống KHÔNG được tính giờ!{Colors.RESET}
Phải có ít nhất 1 người khác cùng có mặt trong kênh thoại để hệ thống ghi nhận.

{Colors.GREEN}{Colors.BOLD}Cách làm siêu đơn giản trong 1 phút:{Colors.RESET}
1. Mở trình duyệt (Chrome / Edge / Cốc Cốc) ở chế độ {Colors.BOLD}ẨN DANH (Ctrl + Shift + N){Colors.RESET}.
2. Truy cập {Colors.CYAN}https://discord.com/app{Colors.RESET} và đăng nhập một tài khoản phụ (Clone / Alt).
3. Cho tài khoản phụ tham gia vào cùng Server & Kênh thoại với tài khoản chính của bạn.
4. Bấm phím {Colors.BOLD}F12{Colors.RESET} (hoặc Chuột phải -> Kiểm tra / Inspect) -> Chọn tab {Colors.BOLD}"Console"{Colors.RESET}.
5. Dán đoạn mã dưới đây vào Console rồi bấm {Colors.BOLD}Enter{Colors.RESET}:
""")

    helper_js_path = os.path.join(SRC_DIR, "viewer_helper.js")
    if os.path.exists(helper_js_path):
        with open(helper_js_path, "r", encoding="utf-8") as f:
            code = f.read()
        print(f"{Colors.CYAN}──────────────────── [ĐOẠN MÃ VIEWER HELPER] ────────────────────{Colors.RESET}")
        print(f"{Colors.DIM}{code}{Colors.RESET}")
        print(f"{Colors.CYAN}─────────────────────────────────────────────────────────────────{Colors.RESET}")
    else:
        print(f"{Colors.RED}Không tìm thấy file viewer_helper.js!{Colors.RESET}")

    print(f"\n{Colors.GREEN}💡 Tác dụng của đoạn mã:{Colors.RESET}")
    print("  • Chống Discord tự ngắt kết nối do treo lâu ('Are you still there?').")
    print("  • Tự động Tắt tiếng (Mute) và Tắt âm thanh (Deafen) để không gây ồn máy.")
    print("  • Giữ phòng thoại hoạt động 24/7 ổn định tuyệt đối.")

    input(f"\n{Colors.CYAN}Bấm Enter để quay lại menu chính...{Colors.RESET}")


def run_headless_mode():
    """Chế độ 3: Headless Gateway Streamer (VPS / Không giao diện)"""
    clear_screen()
    print_banner()
    print(f"""\n{Colors.MAGENTA}{Colors.BOLD}🤖 CHẾ ĐỘ HEADLESS AUTO-STREAMER 24/7 (CHO VPS / CHẠY NGẦM){Colors.RESET}
──────────────────────────────────────────────────────────────────
Chế độ này kết nối trực tiếp vào Discord Gateway & Voice Media Server
bằng Python thuần — không cần mở Discord Desktop, không cần GPU!
""")

    # Kiểm tra thư viện cần thiết cho Headless Mode (Voice v8 + DAVE E2EE)
    missing = []
    for mod in ("websockets", "requests", "cryptography", "nacl", "davey"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print(f"{Colors.RED}[LỖI]{Colors.RESET} Chế độ này yêu cầu cài đặt các thư viện: {', '.join(missing)}.")
        print("Vui lòng mở Terminal và chạy lệnh sau để cài đặt:")
        print(f"\n  {Colors.BOLD}{Colors.GREEN}pip install -r requirements.txt{Colors.RESET}\n")
        input("Bấm Enter để quay lại...")
        return

    import headless_streamer

    print(f"{Colors.CYAN}Nhập thông tin kết nối:{Colors.RESET}")
    streamer_token = input("1. Nhập Token tài khoản Streamer (Nick chính): ").strip()
    if not streamer_token:
        print(f"{Colors.RED}Token không được để trống!{Colors.RESET}")
        input("Bấm Enter để quay lại...")
        return

    # Xác thực token
    ok, res = headless_streamer.check_token(streamer_token)
    if not ok:
        print(f"{Colors.RED}[LỖI XÁC THỰC]{Colors.RESET} {res}")
        input("Bấm Enter để quay lại...")
        return
    print(f"{Colors.GREEN}✔ Đã nhận diện Streamer:{Colors.RESET} {res['tag']} (ID: {res['id']})")

    guild_id = input("\n2. Nhập Server ID (Guild ID): ").strip()
    channel_id = input("3. Nhập Kênh thoại ID (Voice Channel ID): ").strip()

    viewer_token = input("\n4. Nhập Token tài khoản Viewer (Nick phụ - Bấm Enter nếu đã cho nick phụ vào kênh thủ công): ").strip()
    if viewer_token:
        ok_v, res_v = headless_streamer.check_token(viewer_token)
        if ok_v:
            print(f"{Colors.GREEN}✔ Đã nhận diện Viewer:{Colors.RESET} {res_v['tag']}")
        else:
            print(f"{Colors.YELLOW}⚠ Token Viewer không hợp lệ: {res_v}. Bỏ qua tài khoản phụ tự động.{Colors.RESET}")
            viewer_token = None

    print(f"\n{Colors.GREEN}🚀 Đang bắt đầu phiên Headless... Bấm Ctrl+C để dừng.{Colors.RESET}\n")
    start_t = time.time()

    def log_cb(msg):
        print(f"{Colors.CYAN}[{datetime.now().strftime('%H:%M:%S')}]{Colors.RESET} {msg}")

    try:
        import asyncio
        asyncio.run(headless_streamer.run_dual_headless_session(
            streamer_token, viewer_token, guild_id, channel_id, log_cb
        ))
    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Đã dừng phiên Headless.{Colors.RESET}")
    finally:
        elapsed = time.time() - start_t
        if elapsed >= 10:
            rec = tracker.record_session(elapsed)
            print(f"{Colors.GREEN}✔ Đã lưu +{rec['hours']} giờ vào lịch sử!{Colors.RESET}")
        input("\nBấm Enter để quay lại...")


def run_diagnostic_check():
    """Kiểm tra điều kiện và chẩn đoán cấu hình Discord"""
    clear_screen()
    print_banner()
    print(f"\n{Colors.YELLOW}{Colors.BOLD}⚙️ KIỂM TRA ĐIỀU KIỆN & CHẨN ĐOÁN (PRE-FLIGHT CHECKLIST){Colors.RESET}")
    print("──────────────────────────────────────────────────────────────────")

    # 1. Kiểm tra csc.exe
    csc = find_csc()
    if csc:
        print(f"  {Colors.GREEN}✔{Colors.RESET} Trình biên dịch C# Windows (.NET): {Colors.BOLD}ĐÃ CÓ SẴN{Colors.RESET}")
    else:
        print(f"  {Colors.RED}✖{Colors.RESET} Trình biên dịch C# Windows: {Colors.RED}Chưa tìm thấy{Colors.RESET}")

    # 2. Kiểm tra file thực thi stream_screen.exe
    if os.path.exists(EXE_PATH):
        print(f"  {Colors.GREEN}✔{Colors.RESET} File thực thi Stream Target: {Colors.BOLD}SẴN SÀNG{Colors.RESET}")
    else:
        print(f"  {Colors.YELLOW}⚠{Colors.RESET} File thực thi Stream Target: Chưa biên dịch (sẽ tự biên dịch khi chạy)")

    # 3. Kiểm tra file cấu hình
    data = tracker.load_data()
    print(f"  {Colors.GREEN}✔{Colors.RESET} Dữ liệu lịch sử: {Colors.BOLD}ĐÃ ĐỒNG BỘ{Colors.RESET} ({tracker.get_effective_hours(data):.2f} giờ)")

    # 4. Hướng dẫn cài đặt Discord quan trọng
    print(f"\n{Colors.RED}{Colors.BOLD}⚠️ 2 CÀI ĐẶT BẮT BUỘC TRÊN DISCORD ĐỂ ĐƯỢC TÍNH GIỜ:{Colors.RESET}")
    print(f"  1. Vào {Colors.BOLD}Cài đặt người dùng (User Settings ⚙️){Colors.RESET} > {Colors.BOLD}Dữ liệu & Quyền riêng tư (Data & Privacy){Colors.RESET}")
    print(f"     ➔ {Colors.GREEN}{Colors.BOLD}BẬT:{Colors.RESET} 'Sử dụng dữ liệu để cá nhân hóa trải nghiệm Discord' (Use data to personalize my Discord experience)")
    print(f"  2. Vào {Colors.BOLD}Quyền riêng tư hoạt động (Activity Privacy){Colors.RESET}")
    print(f"     ➔ {Colors.GREEN}{Colors.BOLD}BẬT:{Colors.RESET} 'Hiển thị hoạt động hiện tại làm tin nhắn trạng thái'")

    print(f"\n{Colors.YELLOW}{Colors.BOLD}⚠️ QUY TẮC PHÒNG THOẠI:{Colors.RESET}")
    print("  • Trong kênh thoại (Voice Channel) hoặc cuộc gọi PHẢI CÓ TỪ 2 NGƯỜI TRỞ LÊN.")
    print("  • Người xem thứ hai có thể Tắt mic (Mute) và Tắt loa (Deafen), vẫn được tính 100%!")

    input(f"\n{Colors.CYAN}Bấm Enter để quay lại menu chính...{Colors.RESET}")


def set_manual_hours():
    """Nhập số giờ đã có sẵn trên Discord trước khi dùng tool"""
    clear_screen()
    print_banner()
    data = tracker.load_data()
    current_offset = data.get("manual_offset_hours", 0.0)

    print(f"\n{Colors.CYAN}{Colors.BOLD}⏱️ ĐỒNG BỘ SỐ GIỜ ĐÃ CÓ SẴN TRÊN DISCORD{Colors.RESET}")
    print(f"Số giờ bù thủ công hiện tại: {Colors.BOLD}{current_offset} giờ{Colors.RESET}")
    print("Nếu bạn đã từng stream trên Discord trước đây, hãy nhập số giờ đó vào đây")
    print("để bảng tiến trình phản ánh chính xác 100% cấp bậc huy hiệu của bạn.\n")

    val = input("Nhập số giờ (hoặc bấm Enter để giữ nguyên): ").strip()
    if val:
        try:
            h = float(val)
            if h < 0:
                print(f"{Colors.RED}Số giờ không thể âm!{Colors.RESET}")
            else:
                data["manual_offset_hours"] = h
                tracker.save_data(data)
                print(f"{Colors.GREEN}✔ Đã cập nhật thành công: {h} giờ!{Colors.RESET}")
        except ValueError:
            print(f"{Colors.RED}Vui lòng nhập số hợp lệ!{Colors.RESET}")
    input(f"\n{Colors.CYAN}Bấm Enter để quay lại menu...{Colors.RESET}")


def open_web_guide():
    """Mở file index.html trên trình duyệt mặc định"""
    if os.path.exists(INDEX_HTML):
        webbrowser.open(f"file:///{os.path.abspath(INDEX_HTML).replace(os.sep, '/')}")
        print(f"\n{Colors.GREEN}✔ Đã mở trang giao diện web trên trình duyệt!{Colors.RESET}")
    else:
        print(f"{Colors.RED}Không tìm thấy file index.html!{Colors.RESET}")
    time.sleep(1.5)


def main():
    while True:
        print_banner()
        display_status_card()

        print(f"""
{Colors.BOLD}VUI LÒNG CHỌN TÍNH NĂNG:{Colors.RESET}
  {Colors.GREEN}{Colors.BOLD}[1]{Colors.RESET} 🎥 {Colors.BOLD}Bật Cửa Sổ Stream Siêu Nhẹ{Colors.RESET} {Colors.GREEN}(Khuyên Dùng: 100% An Toàn, 0% CPU, Không Cần Token){Colors.RESET}
  {Colors.YELLOW}{Colors.BOLD}[2]{Colors.RESET} 👥 {Colors.BOLD}Công Cụ Treo Tài Khoản Phụ{Colors.RESET} {Colors.YELLOW}(Viewer Helper - Chống Idle Disconnect 24/7){Colors.RESET}
  {Colors.MAGENTA}{Colors.BOLD}[3]{Colors.RESET} 🤖 {Colors.BOLD}Chế Độ Headless Auto-Streamer{Colors.RESET} {Colors.MAGENTA}(Dành cho VPS / Chạy ngầm không mở Discord){Colors.RESET}
  {Colors.CYAN}{Colors.BOLD}[4]{Colors.RESET} ⚙️  {Colors.BOLD}Kiểm Tra Điều Kiện & Chuẩn Đoán{Colors.RESET} (Pre-flight Checklist)
  {Colors.BLUE}{Colors.BOLD}[5]{Colors.RESET} ⏱️  {Colors.BOLD}Đồng Bộ Số Giờ Đã Có Sẵn Trên Discord{Colors.RESET}
  {Colors.HEADER}{Colors.BOLD}[6]{Colors.RESET} 🌐 {Colors.BOLD}Mở Giao Diện Web & Bảng Cấp Bậc{Colors.RESET} (index.html)
  {Colors.DIM}[0] Thoát{Colors.RESET}
""")

        choice = input(f"{Colors.CYAN}Nhập lựa chọn của bạn [0-6]: {Colors.RESET}").strip()

        if choice == "1":
            run_virtual_stream_mode()
        elif choice == "2":
            show_viewer_helper_guide()
        elif choice == "3":
            run_headless_mode()
        elif choice == "4":
            run_diagnostic_check()
        elif choice == "5":
            set_manual_hours()
        elif choice == "6":
            open_web_guide()
        elif choice == "0":
            print(f"\n{Colors.GREEN}Cảm ơn bạn đã sử dụng Discord Streaming Badge Farmer! Hẹn gặp lại!{Colors.RESET}\n")
            break
        else:
            print(f"{Colors.RED}Lựa chọn không hợp lệ. Vui lòng thử lại!{Colors.RESET}")
            time.sleep(1)


if __name__ == "__main__":
    main()
