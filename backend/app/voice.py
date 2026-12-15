"""Local voice. Speech stays on this PC via the Windows speech runtime."""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

from .db import DATA_DIR

VOICE_DIR = DATA_DIR / "voice"
NO_MICROPHONE = "No microphone is available on this PC. Typed chat still works."
NO_SPEAKER = "No speaker is available on this PC. The reply stays in the chat."
NO_SPEECH_HEARD = "No speech was heard on this PC. Typed chat still works."
NO_SPEECH_AUDIO = "No speech audio is ready on this PC. The reply stays in the chat."

_SPEAK = r"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToWaveFile($env:ZENOLITH_WAV)
$synth.Speak($env:ZENOLITH_SAY)
$synth.Dispose()
"""
_LISTEN = r"""
Add-Type -AssemblyName System.Speech
$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine
$engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$engine.SetInputToDefaultAudioDevice()
$engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(3)
$engine.BabbleTimeout = [TimeSpan]::FromSeconds(2)
$engine.EndSilenceTimeout = [TimeSpan]::FromSeconds(1)
$result = $engine.Recognize()
if ($null -eq $result) { exit 2 }
Write-Output $result.Text
"""


def clean_speech_text(text: str) -> str:
    kept = []
    for char in (text or "")[:400]:
        if char.isalnum() or char in " .,?!'-":
            kept.append(char)
        else:
            kept.append(" ")
    return " ".join("".join(kept).split())


def local_audio_devices() -> dict[str, bool]:
    """Default render and capture endpoints on this PC.

    GetDefaultAudioEndpoint only looks up the endpoint. It does not open a capture stream.
    """
    if os.name != "nt":
        return {"microphone": False, "speaker": False}
    try:
        return _query_default_endpoints()
    except Exception:
        return {"microphone": False, "speaker": False}


def microphone_available() -> bool:
    return bool(local_audio_devices()["microphone"])


def speaker_available() -> bool:
    return bool(local_audio_devices()["speaker"])


def synthesize(text: str, dest: Path | None = None) -> Path:
    phrase = clean_speech_text(text)
    if not phrase:
        raise ValueError("Nothing to speak.")
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    target = dest or (VOICE_DIR / f"{uuid.uuid4().hex}.wav")
    env = os.environ.copy()
    env["ZENOLITH_WAV"] = str(target)
    env["ZENOLITH_SAY"] = phrase
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SPEAK],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0 or not target.is_file():
        detail = (completed.stderr or completed.stdout or "speech synthesis failed").strip()
        raise RuntimeError(detail[:300] or NO_SPEECH_AUDIO)
    return target


def play_local(path: Path) -> None:
    if not speaker_available():
        raise RuntimeError(NO_SPEAKER)
    if not path.is_file():
        raise RuntimeError(NO_SPEECH_AUDIO)
    os.startfile(str(path))  # noqa: S606 - plays a wav this PC just wrote


def speak_on_device(text: str, dest: Path | None = None) -> Path:
    if not speaker_available():
        raise RuntimeError(NO_SPEAKER)
    wav = synthesize(text, dest)
    play_local(wav)
    return wav


def listen() -> str:
    if not microphone_available():
        raise RuntimeError(NO_MICROPHONE)
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _LISTEN],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    heard = (completed.stdout or "").strip()
    if completed.returncode != 0 or not heard:
        raise RuntimeError(NO_SPEECH_HEARD)
    return heard


def _query_default_endpoints() -> dict[str, bool]:
    import ctypes
    from ctypes import POINTER, byref, c_void_p, c_wchar_p

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_ulong),
            ("Data2", ctypes.c_ushort),
            ("Data3", ctypes.c_ushort),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    ole32.CLSIDFromString.argtypes = [c_wchar_p, POINTER(GUID)]
    ole32.CLSIDFromString.restype = ctypes.HRESULT
    ole32.CoInitializeEx.argtypes = [c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.HRESULT
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = [
        POINTER(GUID),
        c_void_p,
        ctypes.c_ulong,
        POINTER(GUID),
        POINTER(c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.HRESULT

    def guid_from(text: str) -> GUID:
        value = GUID()
        if ole32.CLSIDFromString(text, byref(value)) != 0:
            raise OSError("The local audio enumerator id could not be read.")
        return value

    coinit_apartment = 0x2
    clsctx_all = 23
    changed_mode = 0x80010106
    hr_init = int(ole32.CoInitializeEx(None, coinit_apartment)) & 0xFFFFFFFF
    if hr_init not in (0, 1) and hr_init != changed_mode:
        return {"microphone": False, "speaker": False}
    owns_init = hr_init in (0, 1)
    enumerator = c_void_p()
    try:
        clsid = guid_from("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
        iid = guid_from("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        created = ole32.CoCreateInstance(byref(clsid), None, clsctx_all, byref(iid), byref(enumerator))
        if created != 0 or not enumerator:
            return {"microphone": False, "speaker": False}
        vtbl = ctypes.cast(enumerator, POINTER(POINTER(c_void_p))).contents
        get_default = ctypes.WINFUNCTYPE(
            ctypes.HRESULT,
            c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            POINTER(c_void_p),
        )(vtbl[4])

        def present(data_flow: int) -> bool:
            device = c_void_p()
            found = get_default(enumerator, data_flow, 0, byref(device))
            if found != 0 or not device:
                return False
            device_vtbl = ctypes.cast(device, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(device_vtbl[2])(device)
            return True

        # eRender = 0, eCapture = 1.
        return {"speaker": present(0), "microphone": present(1)}
    finally:
        if enumerator:
            vtbl = ctypes.cast(enumerator, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])(enumerator)
        if owns_init:
            ole32.CoUninitialize()
