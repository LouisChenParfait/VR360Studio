import ast
import io
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from vr360 import media


ROOT = Path(__file__).resolve().parent.parent


class HiddenProcessTests(unittest.TestCase):
    @unittest.skipUnless(subprocess.os.name == "nt", "Windows process flags")
    def test_windows_helper_hides_console(self):
        kwargs = media.hidden_process_kwargs()
        self.assertEqual(kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
        startup = kwargs["startupinfo"]
        self.assertTrue(startup.dwFlags & subprocess.STARTF_USESHOWWINDOW)
        self.assertEqual(startup.wShowWindow, subprocess.SW_HIDE)

    def test_non_windows_helper_is_empty(self):
        with mock.patch("vr360.media.os.name", "posix"):
            self.assertEqual(media.hidden_process_kwargs(), {})

    def test_all_media_subprocesses_use_hidden_helper(self):
        for relative in ("vr360/media.py", "vr360/pipeline.py", "vr360/flow_encode.py"):
            tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
            calls = [
                node for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "subprocess"
                and node.func.attr in {"run", "Popen"}
            ]
            self.assertTrue(calls, relative)
            for call in calls:
                hidden = any(
                    keyword.arg is None
                    and isinstance(keyword.value, ast.Call)
                    and isinstance(keyword.value.func, ast.Name)
                    and keyword.value.func.id == "hidden_process_kwargs"
                    for keyword in call.keywords
                )
                self.assertTrue(hidden, f"{relative}:{call.lineno} lacks hidden_process_kwargs")

    def test_blocking_media_calls_forward_hidden_flags(self):
        completed = mock.Mock(returncode=0, stdout=b"{}", stderr=b"")
        with mock.patch("vr360.media.subprocess.run", return_value=completed) as run:
            media.run_json(["ffprobe"])
        self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

        audio = np.zeros(4, dtype="<f4").tobytes()
        completed = mock.Mock(returncode=0, stdout=audio, stderr=b"")
        with (
            mock.patch("vr360.media.find_tool", return_value="ffmpeg"),
            mock.patch("vr360.media.subprocess.run", return_value=completed) as run,
        ):
            media.extract_audio("test.mp4")
        self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

        frame = np.zeros((2, 2, 3), dtype=np.uint8).tobytes()
        completed = mock.Mock(returncode=0, stdout=frame, stderr=b"")
        with (
            mock.patch("vr360.media.find_tool", return_value="ffmpeg"),
            mock.patch("vr360.media.subprocess.run", return_value=completed) as run,
        ):
            media.extract_frame("test.mp4", width=2, height=2)
        self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_streaming_encoder_forwards_hidden_flags(self):
        process = mock.Mock()
        process.stderr = io.StringIO("")
        process.poll.return_value = 0
        process.returncode = 0
        with mock.patch("vr360.media.subprocess.Popen", return_value=process) as popen:
            media.run_ffmpeg(["ffmpeg", "-version"])
        self.assertEqual(popen.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
        self.assertEqual(popen.call_args.kwargs["startupinfo"].wShowWindow, subprocess.SW_HIDE)


if __name__ == "__main__":
    unittest.main()
