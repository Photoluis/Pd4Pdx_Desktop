from pathlib import Path
import shutil
import py_compile

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError("Blocco originale non trovato: " + old[:80])
    return text.replace(old, new, 1)

gui = Path("tx_gui.py")
tx = Path("tx_dvbs.py")

g = gui.read_text(encoding="utf-8-sig")
t = tx.read_text(encoding="utf-8-sig")

# GUI: avvio multipiattaforma
g = replace_once(
    g,
    "        with log.open(\"wb\") as stream:",
    """        self.stop_file = folder / "stop.request"
        env = os.environ.copy()
        env["ESP32_DATV_STOP_FILE"] = str(self.stop_file)
        with log.open("wb") as stream:"""
)

g = replace_once(
    g,
    "stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)",
    """stdout=stream, stderr=subprocess.STDOUT,
                                            env=env, start_new_session=(os.name != "nt"))"""
)

# GUI: richiesta di arresto controllato
g = replace_once(
    g,
    '            os.kill(self.live["pid"], signal.SIGINT)',
    """            if os.name == "nt":
                self.stop_file.touch()
            else:
                os.kill(self.live["pid"], signal.SIGINT)"""
)

# GUI: arresto forzato solo in caso di timeout
g = replace_once(
    g,
    '                os.kill(self.live["pid"], signal.SIGKILL if self.forced else signal.SIGTERM)',
    """                if os.name == "nt":
                    if self.process is not None:
                        self.process.kill()
                else:
                    os.kill(self.live["pid"], signal.SIGKILL if self.forced else signal.SIGTERM)"""
)

# FFmpeg: avvio compatibile con Windows
t = replace_once(
    t,
    "start_new_session=True)",
    'start_new_session=(os.name != "nt"))'
)

# TX: controllo della richiesta di arresto
t = replace_once(
    t,
    "        link.configure_pa(a.pa_enable)",
    """        stop_file = os.environ.get("ESP32_DATV_STOP_FILE")
        if stop_file and os.path.exists(stop_file):
            return
        link.configure_pa(a.pa_enable)"""
)

t = replace_once(
    t,
    "        while not a.seconds or time.time() - t_start < a.seconds:",
    """        while not a.seconds or time.time() - t_start < a.seconds:
            if stop_file and os.path.exists(stop_file):
                break"""
)

# Verifica sintattica prima della scrittura
compile(g, str(gui), "exec")
compile(t, str(tx), "exec")

for path, content in [(gui, g), (tx, t)]:
    backup = path.with_suffix(".py.win.bak")
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(content, encoding="utf-8")
    py_compile.compile(str(path), doraise=True)
    print("PATCH OK:", path)

print("Windows patch completed successfully.")
