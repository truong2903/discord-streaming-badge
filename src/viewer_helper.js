/**
 * =============================================================================
 * 🎧 DISCORD STREAM VIEWER HELPER (Dành cho tài khoản phụ / Alt Account)
 * =============================================================================
 * Tác dụng:
 * 1. Chống Discord tự động ngắt kết nối do treo lâu ("Are you still there?").
 * 2. Tự động Deafen (tắt âm thanh) & Mute (tắt mic) để không gây ồn hoặc vọng tiếng.
 * 3. Giữ kết nối Voice Channel ổn định 24/7 để máy chủ Discord ghi nhận giờ Stream cho nick chính.
 * 
 * Hướng dẫn sử dụng:
 * 1. Mở trình duyệt (Chrome, Edge, Brave...) ở chế độ ẨN DANH (Incognito).
 * 2. Đăng nhập tài khoản phụ (Alt Account) vào https://discord.com/app
 * 3. Cho tài khoản phụ tham gia vào cùng Server & Kênh thoại (Voice Channel) với nick chính.
 * 4. Bấm phím F12 (hoặc Chuột phải -> Kiểm tra / Inspect) -> Chọn tab "Console".
 * 5. Dán toàn bộ mã này vào và bấm Enter!
 * =============================================================================
 */

(function () {
    console.clear();
    console.log(
        "%c[STREAM VIEWER HELPER]%c Đang kích hoạt chế độ hỗ trợ treo người xem 24/7...",
        "background: #5865F2; color: #ffffff; font-weight: bold; padding: 4px 8px; border-radius: 4px;",
        "color: #57F287; font-weight: bold;"
    );

    // 1. Chặn popup kiểm tra hoạt động (Idle Disconnect / Inactivity timeout)
    try {
        const originalSetTimeout = window.setTimeout;
        let preventIdleCount = 0;
        
        // Giả lập tương tác chuột nhẹ để Discord luôn xem tab này đang active
        setInterval(() => {
            window.dispatchEvent(new MouseEvent('mousemove', {
                clientX: Math.floor(Math.random() * 100) + 200,
                clientY: Math.floor(Math.random() * 100) + 200,
                bubbles: true
            }));
            preventIdleCount++;
            if (preventIdleCount % 60 === 0) { // Mỗi 30 phút log 1 lần
                console.log(
                    `%c[HOẠT ĐỘNG]%c Đã giữ phòng thoại hoạt động liên tục trong ${(preventIdleCount * 30 / 60).toFixed(0)} phút.`,
                    "color: #5865F2; font-weight: bold;",
                    "color: #dbdee1;"
                );
            }
        }, 30000); // Mỗi 30 giây
    } catch (e) {
        console.error("Lỗi khi thiết lập anti-idle:", e);
    }

    // 2. Tìm và kích hoạt nút Mute + Deafen nếu chưa bật
    setTimeout(() => {
        try {
            // Nút Tắt tiếng (Mute) & Điếc (Deafen) trên thanh điều khiển dưới cùng bên trái
            const buttons = document.querySelectorAll('button[aria-label*="Mute"], button[aria-label*="Deafen"], button[aria-label*="Tắt tiếng"], button[aria-label*="Điếc"]');
            buttons.forEach(btn => {
                const label = btn.getAttribute('aria-label') || '';
                if ((label.includes('Deafen') || label.includes('Điếc')) && !btn.getAttribute('aria-checked')) {
                    btn.click();
                    console.log("%c[TỰ ĐỘNG]%c Đã bật chế độ Tắt âm thanh (Deafen) cho tài khoản phụ.", "color: #FEE75C;", "color: #dbdee1;");
                }
            });
        } catch (e) { }
    }, 2000);

    console.log(
        "%c[THÀNH CÔNG]%c Tài khoản phụ đã sẵn sàng làm người xem! Bạn có thể chuyển sang cửa sổ khác, không đóng tab này là được.",
        "background: #57F287; color: #000000; font-weight: bold; padding: 4px 8px; border-radius: 4px;",
        "color: #ffffff; font-weight: bold;"
    );
})();
