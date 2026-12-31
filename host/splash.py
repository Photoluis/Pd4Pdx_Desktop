"""Splash screen at the start (v0.67.0): the Pd4Pdx film (media/pd4pdx_splash.mp4) with the callsign of the station.

A process of its own, so the film runs smoothly while the main window is being built. It ends when the film is over AND
the program is ready (its input is closed), at a click or a key, or after MAX_S. Without video support: the logo."""
import os
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FILM = os.path.join(HERE, "..", "media", "pd4pdx_splash.mp4")
MAX_S, NO_FILM_S = 30, 2.5
BORDER = 10
STATION = "HAM RADIO STATION"


def launch(call):
    """Process of the splash, or None. finish(process) when the main window is on the screen."""
    try:
        return subprocess.Popen([sys.executable, os.path.abspath(__file__), str(call or "")], stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    except OSError:
        return None


def finish(process):
    if process is not None:
        try:
            process.stdin.close()
        except OSError:
            pass


def splash_width(area_w):
    """v0.73.0 (the user: too big): 28 % of the screen, 420 to 640 pixels (it was half of the screen, up to 1280)."""
    return int(max(420, min(640, area_w * .28))) // 16 * 16


def text_image(text, scale, color="#ffffff"):
    """The callsign in big square pixels, as the letters of the logo: white with a black shadow."""
    from qt import QtCore, QtGui
    f = QtGui.QFont("Consolas")
    f.setStyleHint(QtGui.QFont.Monospace)
    f.setPixelSize(15)
    f.setBold(True)
    f.setStyleStrategy(QtGui.QFont.NoAntialias)
    fm = QtGui.QFontMetrics(f)
    small = QtGui.QImage(fm.horizontalAdvance(text) + 3, fm.height() + 2, QtGui.QImage.Format_ARGB32_Premultiplied)
    small.fill(0)
    p = QtGui.QPainter(small)
    p.setFont(f)
    for dx, col in ((2, "#000000"), (1, color)):
        p.setPen(QtGui.QColor(col))
        p.drawText(dx, fm.ascent() + dx, text)
    p.end()
    return small.scaled(small.width() * scale, small.height() * scale, QtCore.Qt.IgnoreAspectRatio,
                        QtCore.Qt.FastTransformation)


def build(call, film=FILM):
    from qt import QtCore, QtGui, QtWidgets as W

    class Splash(W.QWidget):
        ready = QtCore.pyqtSignal()

        def __init__(self):
            super().__init__(None, QtCore.Qt.SplashScreen | QtCore.Qt.FramelessWindowHint |
                             QtCore.Qt.WindowStaysOnTopHint)
            self.frame, self.frames, self.over, self.program_ready = None, 0, False, False
            area = W.QApplication.primaryScreen().availableGeometry()
            w = splash_width(area.width())
            title = f"{call} {STATION}" if call else STATION
            one = text_image(title, 1).width()
            self.title = text_image(title, max(1, min(3, int(w * .94) // one)))
            self.loading = [text_image("LOADING " + "." * n, 2 if w >= 520 else 1, "#ffd21f") for n in range(5)]
            self.film_rect = QtCore.QRect(BORDER, BORDER, w, w * 9 // 16)
            self.text_h = self.title.height() + self.loading[0].height() + 18
            self.setFixedSize(w + 2 * BORDER, w * 9 // 16 + self.text_h + 2 * BORDER)
            self.move(area.center() - self.rect().center())
            self.dots = 0
            self.dot_timer = QtCore.QTimer(self)
            self.dot_timer.timeout.connect(self.next_dot)
            self.dot_timer.start(350)
            self.ready.connect(self.on_ready)
            QtCore.QTimer.singleShot(MAX_S * 1000, self.end)
            self.player = None
            try:
                from qt import QtMultimedia as M
                self.sink = M.QVideoSink(self)
                self.sink.videoFrameChanged.connect(self.on_frame)
                self.player = M.QMediaPlayer(self)
                self.player.setVideoSink(self.sink)
                self.player.mediaStatusChanged.connect(
                    lambda s: self.film_over() if s in (M.QMediaPlayer.EndOfMedia, M.QMediaPlayer.InvalidMedia) else None)
                self.player.setSource(QtCore.QUrl.fromLocalFile(os.path.abspath(film)))
                self.player.play()
            except Exception:
                self.player = None
            QtCore.QTimer.singleShot(int(NO_FILM_S * 1000), lambda: self.frames or self.film_over())

        def next_dot(self):
            self.dots = (self.dots + 1) % len(self.loading)
            self.update()

        def on_frame(self, f):
            img = f.toImage()
            if not img.isNull():                          # (the last frame stays while the program is loading)
                self.frame, self.frames = img, self.frames + 1
                self.update()

        def film_over(self):
            self.over = True
            self.check()

        def on_ready(self):
            self.program_ready = True
            self.check()

        def check(self):
            if self.over and self.program_ready:
                self.end()

        def end(self):
            self.close()
            W.QApplication.quit()

        def mousePressEvent(self, _e):
            self.end()

        def keyPressEvent(self, _e):
            self.end()

        def paintEvent(self, _e):
            p = QtGui.QPainter(self)
            p.fillRect(self.rect(), QtGui.QColor("#1b222d"))               # dark border, with a thin light edge
            p.setPen(QtGui.QColor("#3a4556"))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))
            p.fillRect(self.rect().adjusted(BORDER, BORDER, -BORDER, -BORDER), QtGui.QColor("#050608"))
            p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            r = self.film_rect
            if self.frame is not None:
                p.drawImage(r, self.frame)
            elif self.over:
                logo = QtGui.QPixmap(os.path.join(HERE, "pd4pdx_logo.png"))
                if not logo.isNull():
                    logo = logo.scaledToWidth(r.width() * 6 // 10, QtCore.Qt.SmoothTransformation)
                    p.drawPixmap(r.center() - logo.rect().center(), logo)
            y = r.bottom() + 7
            p.drawImage((self.width() - self.title.width()) // 2, y, self.title)
            load = self.loading[self.dots]                                 # (left edge fixed: only the dots move)
            p.drawImage((self.width() - self.loading[-1].width()) // 2, y + self.title.height() + 4, load)
    return Splash()


def main():
    from qt import QtWidgets as W
    app = W.QApplication(sys.argv[:1])
    s = build(sys.argv[1] if len(sys.argv) > 1 else "")
    s.show()

    def wait():
        try:
            sys.stdin.buffer.read()                       # until the program closes it (ready, or ended)
        except (OSError, ValueError, AttributeError):
            pass
        s.ready.emit()
    threading.Thread(target=wait, daemon=True).start()
    app.exec()
    os._exit(0)                                           # (the reader may still be waiting: skipped with a click)


if __name__ == "__main__":
    main()
