"""IZ7PDX edition: DirectShow capture, encoder choice, program monitor copy. No hardware, no RF."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import socket
import sys
import unittest

from tx_media import build_media_command, parse_dshow_devices, parse_dshow_options, fit_dshow_capture, ENCODERS
from tx_gui_model import Settings
from tx_dvbs import TsSource, build_parser
import dvbs

DSHOW_LIST = '''[in#0 @ 0000] "OBS Virtual Camera" (video)
[in#0 @ 0000]   Alternative name "@device_sw_{860BB310}"
[in#0 @ 0000] "NDI Webcam Video 1" (video)
[in#0 @ 0000] "Webcam 1 (NDI Webcam Audio)" (audio)
'''
OLD_DSHOW_LIST = '''[dshow @ 01] DirectShow video devices (some may be both video and audio devices)
[dshow @ 01]  "USB Video"
[dshow @ 01]     Alternative name "@device_pnp_x"
[dshow @ 01] DirectShow audio devices
[dshow @ 01]  "Microphone (USB Audio)"
'''


class DirectShowTests(unittest.TestCase):
    def test_device_list_parsing_new_and_old_ffmpeg(self):
        self.assertEqual(parse_dshow_devices(DSHOW_LIST),
                         (["OBS Virtual Camera", "NDI Webcam Video 1"], ["Webcam 1 (NDI Webcam Audio)"]))
        self.assertEqual(parse_dshow_devices(OLD_DSHOW_LIST), (["USB Video"], ["Microphone (USB Audio)"]))

    def test_dshow_camera_with_audio_is_one_input(self):
        cmd = build_media_command('camera', 'NDI Webcam Video 1', 905000, camera_size='1280x720', camera_fps=25,
                                  camera_format='mjpeg', audio_source='dshow',
                                  audio_device='Webcam 1 (NDI Webcam Audio)', windows=True)
        self.assertIn('dshow', cmd)
        self.assertNotIn('v4l2', cmd)
        self.assertIn('video=NDI Webcam Video 1:audio=Webcam 1 (NDI Webcam Audio)', cmd)
        self.assertIn('0:a:0', cmd)
        self.assertEqual(cmd[cmd.index('-video_size') + 1], '1280x720')
        self.assertEqual(cmd[cmd.index('-vcodec') + 1], 'mjpeg')
        self.assertIn('aresample=async=1000', cmd)

    def test_dshow_auto_size_and_silence(self):
        cmd = build_media_command('camera', 'OBS Virtual Camera', 905000, camera_size='auto', windows=True)
        self.assertNotIn('-video_size', cmd)
        self.assertIn('video=OBS Virtual Camera', cmd)
        self.assertIn('1:a:0', cmd)
        self.assertTrue(any(x.startswith('anullsrc') for x in cmd))

    def test_linux_camera_unchanged(self):
        cmd = build_media_command('camera', '/dev/video0', 905000, windows=False)
        self.assertIn('v4l2', cmd)
        self.assertEqual(cmd[cmd.index('-i') + 1], '/dev/video0')

    @unittest.skipUnless(os.name == 'nt', 'Windows camera validation')
    def test_windows_rejects_linux_camera_path(self):
        with self.assertRaises(ValueError):
            Settings(source='camera', camera='/dev/video0').resolve(check_files=True)


OBS_OPTIONS = """[in#0 @ 0001]  Pin "Video Output" (alternative pin name "Output Pin")
[in#0 @ 0001]   pixel_format=nv12  min s=1280x720 fps=25 max s=1280x720 fps=25
[in#0 @ 0001]   pixel_format=yuv420p  min s=1280x720 fps=25 max s=1280x720 fps=25
[in#0 @ 0001]   vcodec=mjpeg  min s=640x480 fps=5 max s=640x480 fps=30
"""


class DshowModeTests(unittest.TestCase):
    def test_parse(self):
        modes = parse_dshow_options(OBS_OPTIONS)
        self.assertEqual(len(modes), 3)
        self.assertEqual(modes[0], {"fmt": "nv12", "w": 1280, "h": 720, "fps_min": 25.0, "fps_max": 25.0})

    def test_obs_fixed_mode(self):
        modes = parse_dshow_options(OBS_OPTIONS)[:2]
        size, fps, fmt, note = fit_dshow_capture(modes, "640x480", 30, "auto")
        self.assertEqual((size, fps, fmt), ("1280x720", 25, "auto"))
        self.assertIn("not offered", note)

    def test_supported_unchanged(self):
        modes = parse_dshow_options(OBS_OPTIONS)
        self.assertEqual(fit_dshow_capture(modes, "640x480", 30, "mjpeg"), ("640x480", 30, "mjpeg", ""))
        self.assertEqual(fit_dshow_capture([], "640x480", 30, "auto"), ("640x480", 30, "auto", ""))

    def test_missing_format_falls_back(self):
        modes = parse_dshow_options(OBS_OPTIONS)[:2]
        size, fps, fmt, note = fit_dshow_capture(modes, "1280x720", 25, "h264")
        self.assertEqual((size, fps, fmt), ("1280x720", 25, "auto"))
        self.assertTrue(note)


class EncoderTests(unittest.TestCase):
    def test_four_encoders(self):
        names = {}
        for key in ENCODERS:
            cmd = build_media_command('test', '', 905000, encoder=key)
            names[key] = cmd[cmd.index('-c:v') + 1]
            self.assertEqual(cmd[cmd.index('-b:v') + 1], cmd[cmd.index('-maxrate') + 1])
            self.assertEqual(cmd[-1], '-')
        self.assertEqual(names, {'x264': 'libx264', 'x265': 'libx265', 'h264_nvenc': 'h264_nvenc', 'hevc_nvenc': 'hevc_nvenc'})

    def test_x264_command_is_the_original(self):
        cmd = build_media_command('test', '', 905000)
        self.assertIn('nal-hrd=cbr:force-cfr=1', cmd)
        self.assertNotIn('aresample=async=1000', cmd)

    def test_unknown_encoder_rejected(self):
        with self.assertRaises(ValueError):
            build_media_command('test', '', 905000, encoder='mpeg2')

    def test_encoder_round_trip(self):
        s = Settings(encoder='hevc_nvenc')
        self.assertIn('--encoder', s.argv())
        self.assertEqual(Settings.from_command([sys.executable, 'host/tx_dvbs.py'] + s.argv()).encoder, 'hevc_nvenc')
        self.assertNotIn('--encoder', Settings().argv())
        self.assertEqual(Settings.from_profile(s.profile()), s)

    def test_preview_output(self):
        cmd = build_media_command('test', '', 905000, output='udp://127.0.0.1:5000?pkt_size=1316')
        self.assertEqual(cmd[-1], 'udp://127.0.0.1:5000?pkt_size=1316')


class MonitorTests(unittest.TestCase):
    def test_real_packets_copied_nulls_not(self):
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx.bind(('127.0.0.1', 0))
        rx.settimeout(2)
        src = TsSource('null', None, 905000)
        src.set_monitor(f"127.0.0.1:{rx.getsockname()[1]}")
        pkt = b'\x47' + bytes(187)
        for _ in range(7):
            src.q.put(pkt)
        data = src.take(10)
        self.assertEqual(len(data), 10 * 188)
        self.assertEqual(src.nulls, 3)
        got = rx.recv(4096)
        self.assertEqual(got, pkt * 7)
        rx.close()

    def test_monitor_argument(self):
        a = build_parser().parse_args(['--test', '--monitor-udp', '127.0.0.1:5000', '--encoder', 'x265'])
        self.assertEqual((a.monitor_udp, a.encoder), ('127.0.0.1:5000', 'x265'))


class LookAndLanguageTests(unittest.TestCase):
    def test_italian_and_back(self):
        import i18n
        try:
            i18n.set_language('it')
            self.assertEqual(i18n.T('Start'), 'Avvia')
            self.assertEqual(i18n.T('Unknown text'), 'Unknown text')
        finally:
            i18n.set_language('en')
        self.assertEqual(i18n.T('Start'), 'Start')

    def test_themes_and_retro_title(self):
        from qt import QtWidgets as _QW; QApplication = _QW.QApplication
        QApplication.instance() or QApplication([])
        import theme
        from retro import pixel_text
        self.assertEqual(set(theme.THEMES), {'pd4pdx', 'dark', 'light'})
        for name in theme.THEMES:
            self.assertIn('QPushButton#start', theme.stylesheet(name))
        img = pixel_text('ESP32-DATV', 6, 40)
        self.assertGreaterEqual(img.height(), 30)


class BandTests(unittest.TestCase):
    def test_bands(self):
        import esp_link
        from band_views import board_supports
        self.assertEqual(esp_link.band_of(2375), (2300.0, 2450.0))
        self.assertEqual(esp_link.band_of(5750), (5650.0, 5850.0))
        self.assertIsNone(esp_link.band_of(3400))
        self.assertTrue(board_supports("esp32c5", 5650, 5850))
        self.assertFalse(board_supports("esp32s3", 5650, 5850))
        self.assertTrue(board_supports("esp32c3", 2300, 2450))

    def test_c5_rates_and_station(self):
        from band_views import BOARD_RATES, station_from_args, station_to_args, STATION_DEFAULT
        self.assertIn(500, BOARD_RATES["esp32c5"])
        self.assertNotIn(1000, BOARD_RATES["esp32c5"])
        self.assertEqual(station_to_args(STATION_DEFAULT), "3 0 31 1 20 30 20 50 300 3 4 5 6 8")
        st = station_from_args("2 1 3 0 10 10 10 10 500 0 1 9 10 23")              # 13 cm PCB, 6 cm IPEX
        self.assertEqual((st["ant13"], st["ant6"], st["on"], st["en"], st["gpio"]), (0, 1, 1, 3, [0, 1, 9, 10, 23]))
        self.assertEqual(station_to_args(st).split()[0], "2")
        old = station_from_args("1 0 31 1 20 30 20 50 300 3 4 5 6 8", legacy=True)  # v0.5.0: one antenna, IPEX
        self.assertEqual((old["ant13"], old["ant6"]), (1, 1))
        self.assertEqual(station_from_args("garbage"), STATION_DEFAULT)
        with self.assertRaises(ValueError):
            station_to_args(dict(STATION_DEFAULT, gpio=[3, 3, 5, 6, 8]))
        with self.assertRaises(ValueError):
            station_to_args(dict(STATION_DEFAULT, gpio=[2, 4, 5, 6, 8]))      # strapping pin

    def test_view_follows_frequency(self):
        from band_views import view_for_frequency, VIEW_BEACON
        self.assertEqual(view_for_frequency(5760.0, "13cm"), "6cm")
        self.assertEqual(view_for_frequency(2375.0, "6cm"), "13cm")
        self.assertEqual(view_for_frequency(2403.75, "qo100"), "qo100")       # QO-100 WB stays
        self.assertEqual(view_for_frequency(2375.0, "qo100"), "13cm")
        self.assertEqual(view_for_frequency(2400.25, "qo100nb"), "qo100nb")
        self.assertEqual(view_for_frequency(2403.75, "6cm"), "13cm")
        self.assertIsNone(view_for_frequency(3500.0, "13cm"))
        self.assertEqual(view_for_frequency(3400.0, "13cm"), "9cm")      # v0.28.0: 9 cm band
        self.assertEqual(VIEW_BEACON, {"13cm": 2375.0, "6cm": 5750.0})

    def test_qo100_nb_narrow_only(self):
        from band_views import nb_blocked
        self.assertTrue(nb_blocked(2400.25, 33000 * 1.35))      # DATV in the NB transponder
        self.assertFalse(nb_blocked(2400.25, 2400))              # SSB-wide
        self.assertFalse(nb_blocked(2403.75, 1000000 * 1.35))    # WB is not NB
        self.assertTrue(nb_blocked(2400.6, 500000 * 1.35))       # wide signal spilling into NB



if __name__ == '__main__':
    unittest.main()
