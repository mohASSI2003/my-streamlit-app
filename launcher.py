import subprocess
import sys
import time
import webbrowser
import socket

PORT = 8501

def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0

def main():
    # إذا البورت مستخدم، افتح المتصفح فقط
    if port_in_use(PORT):
        webbrowser.open(f"http://localhost:{PORT}")
        return

    # تشغيل streamlit
    cmd = [
        sys.executable, "-m", "streamlit", "run", "app.py",
        "--server.address", "127.0.0.1",
        "--server.port", str(PORT),
        "--browser.serverAddress", "localhost",
        "--server.headless", "true",
    ]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # انتظر شوي ثم افتح المتصفح
    time.sleep(2.5)
    webbrowser.open(f"http://localhost:{PORT}")

if __name__ == "__main__":
    main()
