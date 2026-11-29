from __future__ import annotations

import pytest

from aimlab.control.activation import (
    KeyboardActivation,
    UnavailableActivation,
    make_activation,
    virtual_key,
)


def test_virtual_key_mapping():
    assert virtual_key("mouse_right") == 0x02
    assert virtual_key("SHIFT") == 0x10
    assert virtual_key("f12") == 0x7B
    assert virtual_key("a") == ord("A")
    with pytest.raises(ValueError):
        virtual_key("not-a-key")


def test_keyboard_activation_uses_injected_reader():
    seen = []

    def reader(vk):
        seen.append(vk)
        return vk == 0x02

    activation = KeyboardActivation("mouse_right", reader=reader)
    assert activation.pressed() is True
    assert seen == [0x02]


def test_make_activation_off_windows_is_explicitly_unavailable():
    activation = make_activation("mouse_right")
    if activation.available:
        pytest.skip("test host is Windows")
    assert isinstance(activation, UnavailableActivation)
    assert activation.pressed() is False


def test_empty_key_is_disabled():
    activation = make_activation("")
    assert activation.available is False
