"""OpenWing dashboard and floating launcher prototype."""
import tkinter as tk
from app import Window, Panel
from win_target import Target

class Dashboard:
    def __init__(self, root):
        self.root = root
        self.bubble = None
        self.agent = None
        root.title("OpenWing")
        root.geometry("820x520")
        root.minsize(640, 420)
        root.configure(bg="#101620")
        shell = tk.Frame(root, bg="#101620", padx=28, pady=18)
        shell.pack(fill="both", expand=True)
        bar = tk.Frame(shell, bg="#101620")
        bar.pack(fill="x")
        tk.Label(bar, text="OPENWING", bg="#101620", fg="#e9f1ff", font=("Segoe UI", 16, "bold")).pack(side="left")
        tk.Label(bar, text="EARLY PREVIEW", bg="#1b3442", fg="#8bd9ed", padx=8, pady=3, font=("Segoe UI", 9)).pack(side="right")
        hero = tk.Frame(shell, bg="#101620")
        hero.pack(fill="both", expand=True, pady=(18, 8))
        tk.Label(hero, text="READY WHEN YOU ARE", bg="#101620", fg="#51c9e8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(24, 8))
        tk.Label(hero, text="Your agent, on standby.", bg="#101620", fg="white", font=("Segoe UI", 24)).pack(anchor="w")
        tk.Label(hero, text="Mock preview  •  Mic off  •  Desktop off", bg="#101620", fg="#8bd9ed").pack(anchor="w", pady=16)
        tk.Button(hero, text="Launch Agent", command=self.launch, bg="#61c7de", relief="flat", padx=20, pady=8).pack(anchor="w")


    def launch(self):
        if self.bubble is not None:
            return
        self.root.withdraw()
        self.bubble = tk.Toplevel(self.root)
        self.bubble.title("OpenWing")
        self.bubble.geometry("240x120+30+60")
        self.bubble.attributes("-topmost", True)
        self.bubble.configure(bg="#192333")
        self.bubble.protocol("WM_DELETE_WINDOW", self.home)
        tk.Button(self.bubble, text="Open chat", command=self.open_agent).pack(fill="x", padx=16, pady=8)
        tk.Button(self.bubble, text="Dashboard", command=self.home).pack(fill="x", padx=16)

    def home(self):
        self.bubble.destroy()
        self.bubble = None
        self.root.deiconify()

    def open_agent(self):
        if self.agent is not None:
            return
        agent = tk.Toplevel(self.root)
        try:
            self.panel = Panel(agent, Target())
        except Exception:
            agent.destroy()
            raise
        self.agent = agent
        agent.bind("<Destroy>", self.agent_closed, add="+")
        self.bubble.withdraw()

    def agent_closed(self, event):
        if event.widget is self.agent:
            self.panel.desktop.stop()
            self.panel.cancel_background()
            self.agent = None
            self.panel = None
            if self.bubble and self.bubble.winfo_exists():
                self.bubble.deiconify()

if __name__ == "__main__":
    root = tk.Tk()
    Dashboard(root)
    root.mainloop()
