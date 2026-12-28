import ctypes
import sys

import pytest

from ngangtay.adapters.windows import Input, utf16_units


@pytest.mark.skipif(sys.platform != "win32", reason="C types have other sizes elsewhere")
def test_input_has_the_size_windows_expects():
    assert ctypes.sizeof(Input) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


def test_utf16_units():
    assert utf16_units("ạ") == [0x1EA1]
    assert utf16_units("😀") == [0xD83D, 0xDE00]
