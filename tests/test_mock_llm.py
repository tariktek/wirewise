"""Keyword mock (offline mode): words that would match the wrong rule."""

from app.mock_llm import mock_bom

WHEEL_TR = ("Bilgisayardaki yarış oyunları için force feedback'li direksiyon seti: direksiyon açısını ölçen sensör, "
            "gaz ve fren pedalları, vites kulakçıkları. PC'ye USB ile oyun kumandası olarak bağlansın.")


def ids(text):
    return [c.id for c in mock_bom(text).components]


def test_throttle_pedal_is_not_a_gas_sensor():
    for text in (WHEEL_TR, "A sim racing steering wheel with gas pedal and brake pedal, USB to the PC"):
        parts = ids(text)
        assert "mq2" not in parts and "potentiometer_10k" in parts, text
        assert "dc_motor_tt" not in parts  # a steering wheel is not a robot car's wheel
        assert parts[0] == "esp32_s3_devkitc"  # native USB game controller


def test_gas_leak_still_finds_the_gas_sensor():
    assert "mq2" in ids("Mutfakta gaz kaçağını algılayan alarm")
    assert "mq2" in ids("Detect a gas leak. Pedal bin lid opens automatically")


def test_paddle_shifters_are_buttons():
    assert "push_button" in ids(WHEEL_TR)
