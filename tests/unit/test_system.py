from aimlab.system import describe_hardware, select_providers


def test_describe_hardware_keys():
    hw = describe_hardware()
    assert hw["cpu_count"] >= 1
    assert hw["ram_total_mb"] > 0
    assert isinstance(hw["onnx_providers"], list)
    assert isinstance(hw["has_cuda"], bool)


def test_select_providers_returns_list():
    assert isinstance(select_providers(), list)


def test_resolve_provider_chain_explicit_and_unknown():
    import pytest

    from aimlab.system import available_inference_providers, resolve_provider_chain

    available = available_inference_providers()
    if "CPUExecutionProvider" in available:
        assert resolve_provider_chain("cpu") == ["CPUExecutionProvider"]
    with pytest.raises(ValueError):
        resolve_provider_chain("not-a-provider")
