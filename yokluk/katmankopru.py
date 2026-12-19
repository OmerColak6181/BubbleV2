"""Ana süreçten katman.py'yi (xcb) ayrı süreç olarak yönetir."""
import os, subprocess, sys, time


class KatmanKopru:
    def __init__(self, kenar="sag"):
        self.kenar = kenar     # alt / ust / sag / sol
        self.p = None
        self.son = 0

    def ac(self):
        yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "katman.py")
        env = dict(os.environ) if os.name == "nt" else dict(os.environ, QT_QPA_PLATFORM="xcb")
        self.p = subprocess.Popen([sys.executable, yol, self.kenar], stdin=subprocess.PIPE, text=True, env=env)

    def konum(self, x, y):
        if not self.p or time.time() - self.son < 0.03:
            return
        self.son = time.time()
        try:
            self.p.stdin.write(f"{x:.4f} {y:.4f}\n")
            self.p.stdin.flush()
        except Exception:
            pass

    def kapat(self):
        if self.p:
            try:
                self.p.stdin.close()
                self.p.wait(timeout=2)
            except Exception:
                self.p.kill()
            self.p = None
