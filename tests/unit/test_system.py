from aimlab.system import describe_hardware, select_providers


def test_describe_hardware_keys():
    hw = describe_hardware()
    assert hw["cpu_count"] >= 1
    assert hw["ram_total_mb"] > 0
    assert isinstance(hw["onnx_providers"], list)
    assert isinstance(hw["has_cuda"], bool)


def test_select_providers_returns_list():
    assert isinstance(select_providers(), list)
