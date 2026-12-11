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


def test_drone_gets_a_flight_controller_not_an_esp32():
    for text in ("GPS'li, eve dönebilen bir quadcopter drone yapmak istiyorum", "An ArduPilot quadcopter",
                 "A drone with a camera"):
        parts = ids(text)
        assert parts[0] == "pixhawk_6c", text
        assert parts.count("esc_30a_blheli") == 4 and parts.count("brushless_2212_920kv") == 4
        assert {"holybro_pm02_v3", "lipo_3s_2200", "holybro_m10_gps", "elrs_receiver"} <= set(parts)
        assert not {"battery_18650", "tp4056_charger", "adapter_5v_2a", "neo6m_gps"} & set(parts)


def test_robot_car_keeps_a_microcontroller():
    parts = ids("Engelden kaçan iki motorlu robot araba")
    assert parts[0] != "pixhawk_6c" and "esc_30a_blheli" not in parts


def test_stm32_boards_by_name():
    assert ids("Black Pill ile servo kontrolü")[0] == "blackpill_f411"
    assert ids("STM32 Blue Pill LED blink")[0] == "bluepill_f103"
    assert ids("STM32 Nucleo ile sıcaklık")[0] == "nucleo_f401re"


def test_black_pill_is_not_a_battery():
    assert "battery_18650" not in ids("Black Pill ile servo ve OLED ekran")
    assert "battery_18650" in ids("Pil ile çalışan servo")
