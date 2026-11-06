using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using System.Diagnostics;

namespace DiscordStreamFarmer
{
    public class StreamWindowForm : Form
    {
        private System.Windows.Forms.Timer updateTimer;
        private DateTime startTime;
        private string customTitle = "Discord Stream Target - 0% CPU";
        private int pulsePhase = 0;

        public StreamWindowForm(string title)
        {
            if (!string.IsNullOrEmpty(title))
            {
                this.customTitle = title;
            }

            // Cấu hình cửa sổ
            this.Text = this.customTitle;
            this.Size = new Size(620, 360);
            this.MinimumSize = new Size(540, 320);
            this.StartPosition = FormStartPosition.CenterScreen;
            this.BackColor = Color.FromArgb(30, 31, 34); // Discord Dark
            this.ForeColor = Color.FromArgb(219, 222, 225);
            this.DoubleBuffered = true;
            this.Font = new Font("Segoe UI", 9F, FontStyle.Regular);

            this.startTime = DateTime.Now;

            // Timer cập nhật mỗi 1 giây (0.00% CPU overhead)
            this.updateTimer = new System.Windows.Forms.Timer();
            this.updateTimer.Interval = 1000;
            this.updateTimer.Tick += UpdateTimer_Tick;
            this.updateTimer.Start();

            this.Paint += StreamWindowForm_Paint;
            this.Resize += (s, e) => this.Invalidate();
        }

        private void UpdateTimer_Tick(object sender, EventArgs e)
        {
            pulsePhase = (pulsePhase + 1) % 4;
            this.Invalidate();
        }

        private void StreamWindowForm_Paint(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            int w = this.ClientSize.Width;
            int h = this.ClientSize.Height;

            // Nền Gradient tinh tế phong cách Discord
            using (LinearGradientBrush bgBrush = new LinearGradientBrush(
                new Point(0, 0), new Point(w, h),
                Color.FromArgb(24, 25, 28), Color.FromArgb(37, 39, 44)))
            {
                g.FillRectangle(bgBrush, 0, 0, w, h);
            }

            // Khung viền trên cùng (Header Bar)
            using (SolidBrush headerBrush = new SolidBrush(Color.FromArgb(43, 45, 49)))
            {
                g.FillRectangle(headerBrush, 0, 0, w, 52);
            }
            using (Pen borderPen = new Pen(Color.FromArgb(56, 58, 64), 1))
            {
                g.DrawLine(borderPen, 0, 52, w, 52);
            }

            // Chấm đỏ LIVE phát sáng nhấp nháy
            Color liveRed = (pulsePhase % 2 == 0) ? Color.FromArgb(237, 66, 69) : Color.FromArgb(180, 40, 40);
            using (SolidBrush dotBrush = new SolidBrush(liveRed))
            {
                g.FillEllipse(dotBrush, 22, 18, 14, 14);
            }
            if (pulsePhase % 2 == 0)
            {
                using (Pen glowPen = new Pen(Color.FromArgb(80, 237, 66, 69), 3))
                {
                    g.DrawEllipse(glowPen, 20, 16, 18, 18);
                }
            }

            // Text Header "LIVE STREAMING - BADGE FARMER"
            using (Font titleFont = new Font("Segoe UI", 11F, FontStyle.Bold))
            using (SolidBrush textBrush = new SolidBrush(Color.White))
            {
                g.DrawString("LIVE STREAMING (DISCORD BADGE FARMER)", titleFont, textBrush, 46, 15);
            }

            // Badge pill "0.00% CPU"
            using (SolidBrush pillBg = new SolidBrush(Color.FromArgb(40, 50, 80)))
            using (Pen pillBorder = new Pen(Color.FromArgb(88, 101, 242), 1))
            using (Font pillFont = new Font("Segoe UI", 8.5F, FontStyle.Bold))
            using (SolidBrush pillText = new SolidBrush(Color.FromArgb(140, 160, 255)))
            {
                Rectangle pillRect = new Rectangle(w - 120, 14, 100, 24);
                g.FillRectangle(pillBg, pillRect);
                g.DrawRectangle(pillBorder, pillRect);
                StringFormat sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center };
                g.DrawString("⚡ 0.00% CPU", pillFont, pillText, pillRect, sf);
            }

            // Đồng hồ đếm thời gian phiên stream
            TimeSpan elapsed = DateTime.Now - startTime;
            string timeString = string.Format("{0:D2}:{1:D2}:{2:D2}",
                (int)elapsed.TotalHours, elapsed.Minutes, elapsed.Seconds);

            using (Font timeFont = new Font("Consolas", 36F, FontStyle.Bold))
            using (SolidBrush timeBrush = new SolidBrush(Color.FromArgb(88, 101, 242))) // Discord Blurple
            {
                SizeF timeSize = g.MeasureString(timeString, timeFont);
                float tx = (w - timeSize.Width) / 2;
                float ty = 75;
                g.DrawString(timeString, timeFont, timeBrush, tx, ty);
            }

            // Text phụ dưới đồng hồ
            using (Font subFont = new Font("Segoe UI", 9.5F, FontStyle.Regular))
            using (SolidBrush subBrush = new SolidBrush(Color.FromArgb(180, 185, 195)))
            {
                string subText = string.Format("Thời gian phiên live: {0:F2} giờ | Khởi động lúc: {1:HH:mm:ss}",
                    elapsed.TotalHours, startTime);
                SizeF subSize = g.MeasureString(subText, subFont);
                g.DrawString(subText, subFont, subBrush, (w - subSize.Width) / 2, 140);
            }

            // Hộp hướng dẫn bên dưới
            int boxY = 175;
            int boxH = h - boxY - 20;
            if (boxH > 60)
            {
                Rectangle infoBox = new Rectangle(20, boxY, w - 40, boxH);
                using (SolidBrush boxBg = new SolidBrush(Color.FromArgb(32, 34, 37)))
                using (Pen boxBorder = new Pen(Color.FromArgb(50, 53, 59), 1))
                {
                    g.FillRectangle(boxBg, infoBox);
                    g.DrawRectangle(boxBorder, infoBox);
                }

                using (Font tipFont = new Font("Segoe UI", 8.5F, FontStyle.Regular))
                using (Font tipBold = new Font("Segoe UI", 8.5F, FontStyle.Bold))
                using (SolidBrush dimBrush = new SolidBrush(Color.FromArgb(170, 175, 185)))
                using (SolidBrush boldBrush = new SolidBrush(Color.FromArgb(240, 240, 245)))
                using (SolidBrush warnBrush = new SolidBrush(Color.FromArgb(250, 166, 26))) // Discord Warning Yellow
                {
                    int lineY = boxY + 12;
                    g.DrawString("📌 HƯỚNG DẪN TREO HUY HIỆU STREAMING:", tipBold, boldBrush, 32, lineY);
                    lineY += 20;
                    g.DrawString("1. Mở Discord Desktop > Vào Voice Channel (hoặc cuộc gọi riêng).", tipFont, dimBrush, 32, lineY);
                    lineY += 18;
                    g.DrawString("2. Bấm 'Share Your Screen' > Chọn đúng Cửa sổ này để Stream.", tipFont, dimBrush, 32, lineY);
                    lineY += 18;
                    g.DrawString("⚠️ ĐIỀU KIỆN QUYẾT ĐỊNH: Phải có ít nhất 1 người xem (tài khoản phụ/bạn bè) trong phòng thoại!", tipBold, warnBrush, 32, lineY);
                    lineY += 18;
                    g.DrawString("💡 Cửa sổ này chiếm 0% CPU, an toàn 100%, bạn có thể thu nhỏ xuống Taskbar và làm việc khác.", tipFont, dimBrush, 32, lineY);
                }
            }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                if (updateTimer != null)
                {
                    updateTimer.Stop();
                    updateTimer.Dispose();
                }
            }
            base.Dispose(disposing);
        }
    }

    static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string title = args.Length > 0 ? args[0] : "Discord Stream Target - 0% CPU";
            Application.Run(new StreamWindowForm(title));
        }
    }
}
