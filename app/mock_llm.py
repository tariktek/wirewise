"""Keyword-based fake BOM (spec §5.6): offline development, API tests and the eval baseline.

Deliberately simple: it maps English/Turkish keywords to catalog parts, then adds the supply and
helper parts those parts need (dividers for 5V outputs, pull-ups, external supply, battery chain).
"""

from __future__ import annotations

import re
import unicodedata

from app.catalog import Catalog, get_catalog
from collections.abc import Callable

from app.models import (Alternative, Bom, BomComponent, Constraints, Device, Feature, ProductSpec, Research,
                        spec_constraints)

TR_CHARS = set("çğıöşü")
TR_WORDS = {"ve", "bir", "için", "istiyorum", "olan", "ile", "bu", "gibi", "eden", "zaman", "yapmak", "sistem"}


def detect_lang(text: str) -> str:
    low = text.lower()
    if TR_CHARS & set(low) or len(TR_WORDS & set(re.findall(r"\w+", low))) >= 2:
        return "tr"
    return "en"


def _norm(text: str) -> str:
    """Lowercase and fold Turkish letters so 'Sıcaklık' matches 'sicaklik'."""
    text = text.lower().replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


# Phrases whose words would match the wrong rule, rewritten before matching (text is already _norm'ed):
# "gaz pedalı" is a throttle, not gas; a steering wheel is not a robot car's wheel.
_REWRITE = (("steering wheel", "steering"), ("racing wheel", "steering"), ("direksiyon simid", "direksiyon"),
            ("black pill", "blackpill"), ("blue pill", "bluepill"))  # "pill" is not "pil" (battery)
_THROTTLE = re.compile(r"(?<![a-z])ga[sz](?=[^.]{0,25}pedal)")  # "gaz ve fren pedallari", "gas and brake pedals"


def _rewrite(text: str) -> str:
    for old, new in _REWRITE:
        text = text.replace(old, new)
    return _THROTTLE.sub("throttle", text)


# Aircraft and autopilot words: a flight controller (ArduPilot/PX4), not a general-purpose board.
DRONE_WORDS = ("drone", "dron", "quadcopter", "quadkopter", "multicopter", "multirotor", "ardupilot", "pixhawk", "px4",
               "flight controller", "ucus kontrol", "autopilot", "otopilot")


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<![a-z])" + re.escape(_norm(w)), text) for w in words)


# (keywords, [(part id, interface)], role en, role tr)
RULES: list[tuple[tuple[str, ...], list[tuple[str, str]], str, str]] = [
    (("soil", "toprak", "plant", "bitki", "greenhouse", "sera", "irrigat", "sulama", "sulasin"),
     [("soil_moisture_cap", "adc")], "Measures soil moisture", "Toprak nemini ölçer"),
    (("water temp", "su sicakli", "aquarium", "akvaryum", "liquid", "sivi", "pool", "havuz", "waterproof"),
     [("ds18b20_waterproof", "onewire")], "Measures water temperature", "Su sıcaklığını ölçer"),
    (("weather", "hava durumu", "meteoroloji", "pressure", "basinc", "temperature", "sicaklik", "humidity", "nem",
      "thermometer", "termometre", "thermostat", "termostat"),
     [("bme280", "i2c")], "Measures temperature, humidity and pressure", "Sıcaklık, nem ve basıncı ölçer"),
    (("light level", "light sensor", "ambient light", "lux", "isik seviye", "isik sensor", "aydinlik", "parlaklik"),
     [("bh1750", "i2c")], "Measures ambient light", "Ortam ışığını ölçer"),
    (("distance", "mesafe", "ultrasonic", "ultrasonik", "obstacle", "engel", "parking", "park ", "level of water",
      "su seviye"),
     [("hc_sr04", "gpio")], "Measures distance", "Mesafeyi ölçer"),
    (("motion", "hareket", "pir", "intruder", "hirsiz", "presence", "door", "kapi", "bird", "kus"),
     [("hc_sr501", "gpio")], "Detects motion", "Hareketi algılar"),
    (("gas", "gaz", "smoke", "duman", "lpg", "fire", "yangin"),
     [("mq2", "adc")], "Detects gas and smoke", "Gaz ve dumanı algılar"),
    (("vibration", "titresim", "accelerometer", "ivme", "tilt", "egim", "shake", "sarsinti", "deprem", "earthquake"),
     [("adxl345", "i2c")], "Measures vibration and tilt", "Titreşim ve eğimi ölçer"),
    (("mpu6050", "gyro", "jiroskop", "self-balanc", "dengeleyen"),
     [("mpu6050", "i2c")], "Measures tilt and rotation", "Eğimi ve dönüşü ölçer"),
    (("gps", "konum", "location", "tracker", "takip", "navigat"),
     [("neo6m_gps", "uart")], "Gets the position", "Konumu belirler"),
    (("heart", "kalp", "nabiz", "pulse", "spo2", "oksijen", "oxygen"),
     [("max30102", "i2c")], "Measures heart rate and SpO2", "Nabız ve SpO2 ölçer"),
    (("energy", "enerji", "current", "akim", "power consumption", "tuketim", "watt", "solar panel output"),
     [("ina219", "i2c")], "Measures current, voltage and power", "Akım, voltaj ve gücü ölçer"),
    (("voice", "microphone", "mikrofon", "listen", "dinle", "sesli", "speech", "konusma"),
     [("inmp441", "i2s")], "Captures audio", "Sesi kaydeder"),
    (("speaker", "hoparlor", "music", "muzik", "speak", "konus", "assistant", "asistan", "play sound", "ses cal"),
     [("max98357a", "i2s"), ("speaker_4ohm_3w", "power")], "Plays audio", "Ses çalar"),
    (("e-paper", "epaper", "e-ink", "eink", "e-kagit", "calendar", "takvim"),
     [("epaper_29", "spi")], "Low-power display", "Düşük güçlü ekran"),
    (("display", "ekran", "screen", "oled", "show the", "goster"),
     [("ssd1306_oled", "i2c")], "Shows readings", "Değerleri gösterir"),
    (("pump", "pompa", "water the", "irrigat", "sulama", "sulasin", "watering"),
     [("relay_1ch", "gpio"), ("water_pump_5v", "power"), ("diode_1n4007", "power")],
     "Switches the water pump", "Su pompasını çalıştırır"),
    (("relay", "role", "heater", "isitici", "lamp", "lamba", "fan", "socket", "priz"),
     [("relay_1ch", "gpio")], "Switches an external load", "Harici bir yükü açıp kapatır"),
    (("servo", "lock", "kilit", "feeder", "besleyici", "barrier", "bariyer", "valve", "vana"),
     [("sg90_servo", "pwm")], "Moves a mechanism", "Bir mekanizmayı hareket ettirir"),
    (DRONE_WORDS,
     [("holybro_pm02_v3", "power"), ("lipo_3s_2200", "power"), ("esc_30a_blheli", "pwm"), ("esc_30a_blheli", "pwm"),
      ("esc_30a_blheli", "pwm"), ("esc_30a_blheli", "pwm"), ("brushless_2212_920kv", "power"),
      ("brushless_2212_920kv", "power"), ("brushless_2212_920kv", "power"), ("brushless_2212_920kv", "power"),
      ("holybro_m10_gps", "uart"), ("elrs_receiver", "uart")],
     "Flies the aircraft", "Hava aracını uçurur"),
    (("robot", "rc car", "toy car", "araba", "wheel", "tekerlek", "dc motor"),
     [("tb6612fng", "gpio"), ("dc_motor_tt", "power"), ("dc_motor_tt", "power")],
     "Drives the wheels", "Tekerlekleri sürer"),
    (("led strip", "ws2812", "neopixel", "rgb", "led serit", "light effect", "isik efekt", "ambilight", "lighting"),
     [("ws2812b_strip", "gpio"), ("resistor_330r", "power"), ("capacitor_1000uf", "power")],
     "Addressable LED lighting", "Adreslenebilir LED aydınlatma"),
    (("an led", "led light", "status led", "indicator", "led yan", "led yak", "uyari led", "isikli uyari",
      "red led", "green led", "blink"),
     [("led_5mm", "gpio"), ("resistor_330r", "power")], "Visual indicator", "Görsel uyarı"),
    (("pedal", "throttle", "steering", "direksiyon", "sim racing", "potentiometer", "potansiyometre", "knob"),
     [("potentiometer_10k", "adc")], "Reads pedal or wheel position", "Pedal ya da direksiyon konumunu okur"),
    (("joystick", "kumanda kolu", "gamepad", "oyun kolu"),
     [("joystick_ky023", "adc"), ("push_button", "gpio")], "Game controller input", "Oyun kolu girişi"),
    (("button", "buton", "dugme", "paddle", "shifter", "vites"),
     [("push_button", "gpio")], "User input", "Kullanıcı girişi"),
    (("lora", "long range", "uzun menzil", "kilometre", " km", "remote field", "uzak tarla"),
     [("rfm95w_lora", "spi")], "Long-range radio link", "Uzun menzilli telsiz bağlantı"),
    (("lte", "4g", "gsm", "sms", "cellular", "hucresel", "sim card", "sim kart"),
     [("sim7600_lte", "uart")], "Mobile network link", "Mobil şebeke bağlantısı"),
]

MISSING = {
    ("rfid", "nfc"): "RFID/NFC reader", ("fingerprint", "parmak izi"): "fingerprint sensor",
    ("load cell", "weight", "agirlik", "tarti", "scale"): "load cell + HX711", ("co2", "karbondioksit"): "CO2 sensor",
    ("keypad", "tus takimi"): "keypad", ("buzzer", "siren"): "buzzer", ("reed", "magnetic switch"): "reed switch",
    ("rain", "yagmur"): "rain sensor", ("uv",): "UV sensor",
}

INSTANCE_NAMES = {
    "water_pump_5v": "pump", "hc_sr04": "ultrasonic", "hc_sr501": "pir", "dc_motor_tt": "motor",
    "voltage_divider": "div", "resistor_4k7_pullup": "r_pullup", "resistor_330r": "r_series",
    "capacitor_1000uf": "cap", "diode_1n4007": "diode", "adapter_5v_2a": "psu", "battery_18650": "bat",
    "lm2596_buck": "buck", "tp4056_charger": "charger", "mt3608_boost": "boost", "solar_panel_6v": "solar", "pi_camera_v3": "cam",
    "ov2640": "cam", "soil_moisture_cap": "soil", "ds18b20_waterproof": "temp", "relay_1ch": "relay",
    "ws2812b_strip": "strip", "max98357a": "amp", "speaker_4ohm_3w": "speaker", "inmp441": "mic",
    "ssd1306_oled": "oled", "epaper_29": "epaper", "rfm95w_lora": "lora", "sim7600_lte": "lte",
    "neo6m_gps": "gps", "tb6612fng": "driver", "sg90_servo": "servo", "led_5mm": "led", "push_button": "button",
    "joystick_ky023": "joystick", "holybro_pm02_v3": "pm", "lipo_3s_2200": "lipo", "esc_30a_blheli": "esc",
    "holybro_m10_gps": "gps", "elrs_receiver": "rx", "brushless_2212_920kv": "motor",
}
# A drone that also sees or thinks: a companion computer (Raspberry Pi) beside the flight controller.
COMPANION_WORDS = ("raspberry", "companion", "yardimci bilgisayar", "camera", "kamera", "vision", "goruntu isle",
                   "object detect", "nesne tani", "face recogn", "yuz tani", "yapay zeka", "artificial intel", "opencv")
FLIGHT_PARTS = {"holybro_pm02_v3", "lipo_3s_2200", "esc_30a_blheli", "brushless_2212_920kv", "holybro_m10_gps",
                "elrs_receiver"}
REPEATED_PARTS = {"dc_motor_tt", "esc_30a_blheli", "brushless_2212_920kv"}  # one instance per motor

WIFI_WORDS = ("wifi", "wi-fi", "phone", "telefon", "internet", "notif", "bildirim", "app", "uygulama", "cloud",
              "bulut", "online", "web", "stream", "yayin", "remote", "uzaktan", "home assistant", "mqtt", "telegram")
BLE_WORDS = ("bluetooth", "ble")
BATTERY_WORDS = ("battery", "pil", "batarya", "portable", "tasinabilir", "wireless", "kablosuz", "solar", "gunes")
SOLAR_WORDS = ("solar", "gunes")
HID_WORDS = ("gamepad", "joystick", "keyboard", "klavye", "mouse", "fare", "oyun kolu", "kumanda", "controller",
             "steering", "direksiyon", "sim racing")

TEXT = {
    "en": {
        "summary": "{n}-part design built around {board}.",
        "board_role": "Main controller", "board_why": "Has the interfaces and wireless this project needs.",
        "why": "Common, well-supported part from the catalog.",
        "helper_div": "Drops a 5V output to 3.3V", "helper_pull": "Pull-up for the 1-Wire data line",
        "psu": "External 5V supply for the loads", "bat": "Battery", "chg": "Charges and protects the battery",
        "boost": "Steps the battery up to 5V", "solar": "Charges the battery",
        "q_what": "What should the device measure or control?",
        "q_where": "Where will it run, and how will it be powered (USB, adapter, battery)?",
        "q_notify": "How do you want to see the results (display, phone, nothing)?",
        "q_link": "Should it connect to the computer by USB cable or wirelessly over Bluetooth (with a battery)?",
        "assume_usb": "Powered from USB unless loads need more.",
        "assume_wifi": "WiFi is available where the device runs.",
        "power_usb": "USB 5V powers the board.", "power_ext": "A 5V 2A adapter powers the loads; grounds are shared.",
        "power_bat": "An 18650 cell charged by a TP4056 powers the system.",
    },
    "tr": {
        "summary": "{board} etrafında kurulmuş {n} parçalı bir tasarım.",
        "board_role": "Ana kontrol kartı", "board_why": "Projenin ihtiyaç duyduğu arayüzlere ve kablosuz bağlantıya sahip.",
        "why": "Katalogdaki yaygın ve iyi desteklenen bir parça.",
        "helper_div": "5V çıkışı 3.3V'a düşürür", "helper_pull": "1-Wire veri hattı için pull-up",
        "psu": "Yükler için harici 5V besleme", "bat": "Pil", "chg": "Pili şarj eder ve korur",
        "boost": "Pil voltajını 5V'a yükseltir", "solar": "Pili şarj eder",
        "q_what": "Cihaz neyi ölçmeli ya da neyi kontrol etmeli?",
        "q_where": "Nerede çalışacak ve nasıl beslenecek (USB, adaptör, pil)?",
        "q_notify": "Sonuçları nasıl görmek istersin (ekran, telefon, hiçbiri)?",
        "q_link": "Bilgisayara USB kabloyla mı, yoksa Bluetooth ile kablosuz (pilli) mi bağlansın?",
        "assume_usb": "Yükler daha fazlasını gerektirmedikçe USB ile beslenir.",
        "assume_wifi": "Cihazın çalıştığı yerde WiFi var.",
        "power_usb": "Kart USB 5V ile beslenir.", "power_ext": "Yükleri 5V 2A adaptör besler; topraklar ortaktır.",
        "power_bat": "TP4056 ile şarj edilen bir 18650 pil sistemi besler.",
    },
}


def _pick_board(t: str, part_ids: list[str], constraints: Constraints, catalog: Catalog) -> str:
    if constraints.board and constraints.board in catalog.pinouts:
        return constraints.board
    if _has(t, DRONE_WORDS):
        return "pixhawk_6c"
    if _has(t, ("pico",)):  # before "raspberry": "Raspberry Pi Pico W" is a Pico, not a Pi 5
        return "pico_w"
    if _has(t, ("esp32-s3", "esp32 s3", "esp32s3")):
        return "esp32_s3_devkitc"
    if _has(t, ("raspberry", "face recogn", "yuz tanima", "computer vision", "goruntu isleme", "object detect")):
        return "raspberry_pi_5"
    if _has(t, ("camera", "kamera", "photo", "fotograf", "video")):
        return "esp32_cam"
    if _has(t, ("black pill", "blackpill", "f411")):
        return "blackpill_f411"
    if _has(t, ("blue pill", "bluepill", "f103")):
        return "bluepill_f103"
    if _has(t, ("stm32", "nucleo")):
        return "nucleo_f401re"
    if _has(t, ("arduino nano", "nano")):
        return "arduino_nano"
    if _has(t, ("arduino", "uno")):
        return "arduino_uno_r4_wifi"
    if _has(t, ("pico", "micropython")):
        return "pico_w"
    if {"inmp441", "max98357a"} & set(part_ids):
        return "esp32_s3_devkitc"
    if _has(t, ("usb", "hid")) and _has(t, HID_WORDS):
        return "esp32_s3_devkitc"  # native USB: can be a keyboard/mouse/gamepad
    return "esp32_devkitc"


def mock_bom(description: str, constraints: Constraints | None = None, catalog: Catalog | None = None,
             keep: Callable[[str], bool] | None = None,
             extra_parts: tuple[tuple[str, str, str], ...] = ()) -> Bom:
    """The keyword BOM. `keep` and `extra_parts` cut one device out of a project of separate devices."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    lang = detect_lang(description)
    tx = TEXT[lang]
    t = _rewrite(_norm(description))

    picked: list[tuple[str, str, str]] = []  # (id, interface, role)
    for words, parts, role_en, role_tr in RULES:
        if _has(t, words):
            for pid, iface in parts:
                if pid == "relay_1ch" and any(p[0] == "relay_1ch" for p in picked):
                    continue
                if pid not in REPEATED_PARTS and any(p[0] == pid for p in picked):
                    continue
                picked.append((pid, iface, role_en if lang == "en" else role_tr))
    # Temperature words also match "water temperature": keep one sensor for one need.
    ids = [p[0] for p in picked]
    if "ds18b20_waterproof" in ids and "bme280" in ids and not _has(t, ("humidity", "nem", "weather", "hava",
                                                                       "pressure", "basinc")):
        picked = [p for p in picked if p[0] != "bme280"]
    # "toprak nemi" (soil moisture) is not air humidity.
    if "soil_moisture_cap" in ids and "bme280" in ids and not _has(
            t, ("weather", "hava", "pressure", "basinc", "temperature", "sicaklik", "air humid", "hava nem")):
        picked = [p for p in picked if p[0] != "bme280"]
    if keep is not None:
        picked = [p for p in picked if keep(p[0])]
    picked += [p for p in extra_parts if p[0] in REPEATED_PARTS or not any(q[0] == p[0] for q in picked)]

    board = _pick_board(t, [p[0] for p in picked], constraints, catalog)
    if board == "esp32_cam":
        picked.insert(0, ("ov2640", "camera", "Takes pictures" if lang == "en" else "Fotoğraf çeker"))
    if board == "raspberry_pi_5" and _has(t, ("camera", "kamera", "vision", "goruntu", "face", "yuz", "object")):
        picked.insert(0, ("pi_camera_v3", "csi", "Captures images" if lang == "en" else "Görüntü yakalar"))
    board_c = catalog.get(board)
    po = catalog.pinout(board)
    flight = "flight_controller" in board_c.provides
    companion = flight and _has(t, COMPANION_WORDS)
    if flight:  # the autopilot's GPS has a compass on the GPS1 socket; a bare NEO-6M is not needed
        if any(p[0] == "holybro_m10_gps" for p in picked):
            picked = [p for p in picked if p[0] != "neo6m_gps"]
        if companion:  # a Raspberry Pi beside the flight controller sees with the camera; its own 5V supply
            if _has(t, ("camera", "kamera", "vision", "goruntu", "face", "yuz", "object", "nesne")):
                picked.append(("pi_camera_v3", "csi", "Captures images for the companion computer" if lang == "en"
                               else "Yardımcı bilgisayar için görüntü yakalar"))
            picked.append(("lm2596_buck", "power", "Feeds the companion computer 5V from the LiPo" if lang == "en"
                           else "Yardımcı bilgisayarı LiPo'dan 5V ile besler"))
    else:  # flight-controller parts only make sense on a flight controller
        picked = [p for p in picked if p[0] not in FLIGHT_PARTS]

    connectivity: list[str] = []
    wants_wifi = constraints.wireless == "wifi" or _has(t, WIFI_WORDS) or board == "esp32_cam"
    if wants_wifi and "wifi" in board_c.provides:
        connectivity.append("wifi")
    if (constraints.wireless == "ble" or _has(t, BLE_WORDS)) and "ble" in board_c.provides:
        connectivity.append("ble")
    if any(p[0] == "rfm95w_lora" for p in picked):
        connectivity.append("lora")
    if any(p[0] == "sim7600_lte" for p in picked):
        connectivity.append("lte")

    # Helpers ---------------------------------------------------------------------------------
    three_v3 = po.logic_v < 4.5 and not po.five_v_tolerant
    extras: list[tuple[str, str, str]] = []
    for pid, _, _ in picked:
        comp = catalog.get(pid)
        if three_v3 and any((p.output_v or 0) >= 4.5 for p in comp.pins):
            extras.append(("voltage_divider", "power", tx["helper_div"]))
        if any(p.type == "onewire" for p in comp.pins) and not any(e[0] == "resistor_4k7_pullup" for e in extras):
            extras.append(("resistor_4k7_pullup", "power", tx["helper_pull"]))

    battery = constraints.battery_powered or _has(t, BATTERY_WORDS) or any(p[0] == "dc_motor_tt" for p in picked)
    if constraints.battery_powered is False or flight:
        battery = False  # an aircraft's LiPo and power module are already picked
    heavy = any(catalog.get(p[0]).peak_current_ma > 300 or "external_5v_supply" in catalog.get(p[0]).needs
                for p in picked)
    power_plan = [tx["power_usb"]]
    if battery:
        extras += [("battery_18650", "power", tx["bat"]), ("tp4056_charger", "power", tx["chg"])]
        has_vsys = any(r.voltage is None and r.accepts and r.accepts[0] <= 3.0 for r in po.power_rails)
        if not has_vsys or heavy:
            extras.append(("mt3608_boost", "power", tx["boost"]))
        if _has(t, SOLAR_WORDS):
            extras.append(("solar_panel_6v", "power", tx["solar"]))
        power_plan = [tx["power_bat"]]
    elif heavy and not flight:
        extras.append(("adapter_5v_2a", "power", tx["psu"]))
        power_plan.append(tx["power_ext"])

    # BOM ---------------------------------------------------------------------------------------
    comps = [BomComponent(instance_id="board", id=board, quantity=1, role=tx["board_role"],
                          interface="power", why=tx["board_why"])]
    if companion:
        comps.append(BomComponent(
            instance_id="companion", id="raspberry_pi_5", quantity=1, interface="uart",
            role="Companion computer: image processing, talks MAVLink to the flight controller" if lang == "en"
            else "Yardımcı bilgisayar: görüntü işler, uçuş kartıyla MAVLink konuşur",
            why="The flight controller flies; a Linux board does the vision work beside it." if lang == "en"
            else "Uçuş kartı uçurur; yanındaki Linux kart görüntü işini yapar."))
    counts: dict[str, int] = {}
    for pid, iface, role in picked + extras:
        counts[pid] = counts.get(pid, 0) + 1
        base = INSTANCE_NAMES.get(pid, re.sub(r"_.*", "", pid))
        comps.append(BomComponent(instance_id=f"{base}{counts[pid]}", id=pid, quantity=1, role=role,
                                  interface=iface, why=tx["why"]))

    questions: list[str] = []
    if not picked:
        questions = [tx["q_what"], tx["q_where"], tx["q_notify"]]
    elif _has(t, HID_WORDS) and not _has(t, ("usb", "bluetooth", "ble", "kablosuz", "wireless")):
        questions = [tx["q_link"]]
    alternatives = []
    if any(p[0] == "bme280" for p in picked):
        alternatives.append(Alternative(replace_id="bme280", with_id="sht31",
                                        tradeoff="More accurate humidity, no pressure." if lang == "en"
                                        else "Daha hassas nem ölçümü, basınç yok."))
    if board == "esp32_devkitc":
        alternatives.append(Alternative(replace_id="esp32_devkitc", with_id="pico_w",
                                        tradeoff="Cheaper, MicroPython friendly, only 3 ADC inputs." if lang == "en"
                                        else "Daha ucuz, MicroPython dostu, yalnızca 3 ADC girişi."))
    missing = [name for words, name in MISSING.items() if _has(t, words)]

    return Bom(
        project_summary=tx["summary"].format(n=len(comps), board=board_c.name),
        assumptions=[tx["assume_usb"] if not battery else tx["power_bat"]]
        + ([tx["assume_wifi"]] if "wifi" in connectivity else []),
        clarifying_questions=questions,
        components=comps,
        alternatives=alternatives,
        power_plan=" ".join(power_plan),
        missing_from_catalog=missing,
        connectivity=connectivity,
    )


# ---------------------------------------------------------------------------------------------
# Product spec (spec_writer node offline)
# ---------------------------------------------------------------------------------------------

SPEC_TEXT = {
    "en": {"type": "Maker device (keyword-based mock spec)", "use": "Built and used by the maker who described it.",
           "feedback": "Status shown on the serial monitor"},
    "tr": {"type": "Maker cihazı (anahtar kelimeye dayalı deneme tanımı)",
           "use": "Onu anlatan maker tarafından kurulur ve kullanılır.", "feedback": "Durum seri monitörde gösterilir"},
}
_OUTPUT_CATEGORIES = {"actuator", "display"}


# Offline architect: a plain circuit only when a topology with a reference circuit clearly matches.
MOCK_TOPOLOGY_SCORE = 5.0


def mock_architecture(description: str, constraints: Constraints, requested: str = "") -> tuple[str, str]:
    """(architecture, topology id) the offline spec writer picks. Explicit requests win; otherwise the best
    topology with a reference circuit, when it scores well, makes the plan mcu_less."""
    from app.topology import architecture_hint, get_index, has_template

    if constraints.board and constraints.board not in ("auto", "none"):
        return "mcu", ""
    if constraints.board != "none" and constraints.wireless not in (None, "none"):
        return "mcu", ""  # a wireless link needs a microcontroller
    requested = requested or ("mcu_less" if constraints.board == "none" else architecture_hint(description)[0])
    if requested == "mcu":
        return "mcu", ""
    hits = get_index().search(description, limit=8)
    if requested == "mcu_less":
        hits = [h for h in hits if has_template(h.id)]
    if not hits or not has_template(hits[0].id) or not _template_covers(description, hits[0].id):
        return "mcu", ""
    if requested == "mcu_less" or hits[0].score >= MOCK_TOPOLOGY_SCORE:
        return "mcu_less", hits[0].id
    return "mcu", ""


# Part families a request can name (folded words) and the catalog ids that provide them. The offline
# architect takes a reference circuit only when it has every family the request names (a doorbell is
# button + buzzer: the button + LED circuit does not fit).
_FAMILIES = [
    (("buzzer", "zil", "siren", "beep", "bip", "alarm", "sesli", "oten", "otsun"), {"buzzer_active_5v"}),
    (("button", "buton", "dugme", "basinca"), {"push_button"}),
    (("touch", "dokun"), set()), (("knock", "vibrat", "titresim", "tilt", "egim"), set()),
    (("ultrason", "distance", "mesafe", "motion", "hareket", "pir"), set()),
    (("gas", "gaz", "flame", "alev", "fire", "yangin", "smoke", "duman"), set()),
    (("temperat", "sicaklik", "termostat", "thermostat", "humid", "nem", "moisture"), set()),
    (("clap", "alkis", "sound", "microphone", "mikrofon"), set()),
    (("magnet", "miknatis", "hall", "reed", "door", "kapi"), {"reed_switch"}),
    (("dark", "karanl", "karar", "night", "gece", "ldr"), {"ldr_5mm"}),
    (("second", "saniye", "minute", "dakika", "count", "say"), {"ne555", "cd4017b"}),
    (("motor", "fan", "pump", "pompa", "relay", "role", "vantilator"), set()),
]


def _template_covers(description: str, topology_id: str) -> bool:
    from app.topology import get_index

    ids = {b["id"] for b in get_index().get(topology_id)["template"]["bom"]}
    text = _norm(description)
    return all(ids & need for words, need in _FAMILIES if _has(text, words))


_TOPOLOGY_TEXT = {
    "en": {"type": "Simple circuit without a microcontroller", "why": "A plain circuit does this job: no board or code needed.",
           "use": "Built on a breadboard by the maker who described it.", "assume": "Runs from a battery."},
    "tr": {"type": "Mikrodenetleyicisiz basit devre", "why": "Bu iş basit bir devreyle yapılır: kart ya da kod gerekmez.",
           "use": "Onu anlatan maker tarafından breadboard üzerinde kurulur.", "assume": "Pille çalışır."},
}


def _mcu_less_spec(description: str, topology_id: str, catalog: Catalog) -> ProductSpec:
    from app.topology import template_bom

    lang = detect_lang(description)
    tt = _TOPOLOGY_TEXT[lang]
    bom = template_bom(topology_id, lang)
    roles = {"sensor": [], "out": []}
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp and comp.category == "sensor" or c.id in ("push_button", "potentiometer"):
            roles["sensor"].append(c.role)
        elif comp and comp.category in _OUTPUT_CATEGORIES:
            roles["out"].append(c.role)
    summary = " ".join(description.split())
    return ProductSpec(
        product_type=tt["type"], summary=summary if len(summary) <= 200 else summary[:197].rstrip() + "...",
        use=tt["use"], inputs=list(dict.fromkeys(roles["sensor"])), outputs=list(dict.fromkeys(roles["out"])),
        link=[], power="battery", architecture="mcu_less", topology=topology_id, architecture_why=tt["why"],
        assumptions=[tt["assume"]],
    )


def mock_spec(description: str, constraints: Constraints | None = None, catalog: Catalog | None = None,
              requested: str = "") -> ProductSpec:
    """A product spec read off the keyword BOM: inputs are the sensors, outputs the actuators/displays.
    A request a reference circuit covers (blink an LED, night light) gets a mcu_less spec instead."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    arch, topology_id = mock_architecture(description, constraints, requested)
    if arch == "mcu_less":
        return _mcu_less_spec(description, topology_id, catalog)
    bom = mock_bom(description, constraints, catalog)
    lang = detect_lang(description)
    st = SPEC_TEXT[lang]
    by_cat: dict[str, list[str]] = {}
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp and c.role not in by_cat.setdefault(comp.category, []):
            by_cat[comp.category].append(c.role)
    ids = {c.id for c in bom.components}
    link: list = list(bom.connectivity)
    if _has(_rewrite(_norm(description)), HID_WORDS) and _has(_norm(description), ("usb",)):
        link.insert(0, "usb_hid")
    power = ("battery_solar" if "solar_panel_6v" in ids else "battery" if "battery_18650" in ids
             else "adapter" if "adapter_5v_2a" in ids else "usb")
    summary = " ".join(description.split())
    return ProductSpec(
        product_type=st["type"],
        summary=summary if len(summary) <= 200 else summary[:197].rstrip() + "...",
        use=st["use"],
        inputs=by_cat.get("sensor", []),
        outputs=[r for cat in _OUTPUT_CATEGORIES for r in by_cat.get(cat, [])] or [st["feedback"]],
        link=link,
        power=power,
        assumptions=bom.assumptions,
        clarifying_questions=bom.clarifying_questions,
        devices=mock_devices(description),
    )


def mock_bom_for_spec(description: str, spec: ProductSpec | None, constraints: Constraints | None = None,
                      catalog: Catalog | None = None) -> Bom:
    """The keyword BOM, steered by the user's edits to the spec: inputs/outputs they added and their
    answers are read as extra keywords; power and link fill gaps in the constraints."""
    constraints = constraints or Constraints()
    if spec is None:
        return mock_bom(description, constraints, catalog)
    if spec.architecture == "mcu_less":
        from app.topology import has_template, template_bom

        lang = detect_lang(description)
        if spec.topology and has_template(spec.topology):
            return template_bom(spec.topology, lang, spec.summary)
        q = ("Which circuit should this be? The offline planner has no reference circuit for it."
             if lang == "en" else "Bu hangi devre olmalı? Çevrimdışı planlayıcıda bunun için referans devre yok.")
        return Bom(project_summary=spec.summary, components=[], clarifying_questions=[q])
    if len(spec.devices) >= 2:
        return mock_multi_bom(description, spec.devices, spec_constraints(constraints, spec), catalog, constraints)
    base = mock_spec(description, constraints, catalog, "mcu")
    added = [x for x in spec.inputs + spec.outputs if x not in base.inputs + base.outputs]
    added += [a.answer for a in spec.answers if a.answer.strip()]
    text = " ".join([description, *added])
    return mock_bom(text, spec_constraints(constraints, spec), catalog)


# ---------------------------------------------------------------------------------------------
# Separate devices (an RF transmitter and its receiver, a remote and its car, a sensor node and its gateway)
# ---------------------------------------------------------------------------------------------

# (kind, words of the first unit, words of the second unit). Both ends must be named.
_DEVICE_PAIRS = [
    ("radio", ("verici", "transmitter", "sender", "gonderici"), ("alici", "receiver")),
    ("remote", ("kumanda", "remote control", "remote-control", "uzaktan kontrol"),
     ("araba", "car", "arac", "robot", "tekne", "boat", "tank", "rover")),
    ("node", ("node", "dugum", "sensor istasyon", "sensor station"), ("gateway", "ag gecidi", "ag gecid")),
]
_DEVICE_NAMES = {
    "radio": (("tx", "Transmitter", "Verici"), ("rx", "Receiver", "Alıcı")),
    "remote": (("remote", "Remote control", "Kumanda"), ("vehicle", "Vehicle", "Araç")),
    "node": (("node", "Sensor node", "Sensör düğümü"), ("gateway", "Gateway", "Ağ geçidi")),
}
_DEVICE_PURPOSE = {
    "en": ("Reads the inputs and sends them by radio.", "Receives the radio messages and drives the outputs."),
    "tr": ("Girişleri okur ve telsizle gönderir.", "Telsiz mesajlarını alır ve çıkışları sürer."),
}
# Parts a person handles: they stay on the first unit (the remote, the transmitter).
_HAND_INPUTS = {"joystick_ky023", "push_button", "potentiometer_10k"}


def _picked_ids(t: str) -> list[str]:
    return [pid for words, parts, _, _ in RULES if _has(t, words) for pid, _ in parts]


def _device_kind(description: str) -> str:
    t = _rewrite(_norm(description))
    if _has(t, DRONE_WORDS):
        return ""  # an aircraft's RC transmitter is bought ready-made: one device
    return next((kind for kind, a, b in _DEVICE_PAIRS if _has(t, a) and _has(t, b)), "")


def mock_devices(description: str) -> list[Device]:
    """The separate units a request names at both ends; [] for one device."""
    kind = _device_kind(description)
    if not kind:
        return []
    lang = detect_lang(description)
    return [Device(id=i, name=en if lang == "en" else tr, purpose=_DEVICE_PURPOSE[lang][n])
            for n, (i, en, tr) in enumerate(_DEVICE_NAMES[kind])]


def mock_multi_bom(description: str, devices: list[Device], constraints: Constraints | None = None,
                   catalog: Catalog | None = None, form: Constraints | None = None) -> Bom:
    """One keyword BOM per device: the first unit gets the inputs, the second the outputs (on a remote-
    controlled vehicle the sensors ride on the vehicle), each its own board, power and the same radio.
    `form` is the form's own constraints: a handheld remote runs on a battery unless the form says no."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    lang = detect_lang(description)
    t = _rewrite(_norm(description))
    kind = _device_kind(description) or "radio"
    radio: tuple[str, str, str] | None = None
    if _has(t, ("nrf24", "nrf 24", "2.4 ghz", "2,4 ghz")) and catalog.get("nrf24l01_module") is not None:
        radio = ("nrf24l01_module", "spi", "2.4 GHz radio link" if lang == "en" else "2,4 GHz telsiz bağlantı")
    elif _has(t, ("lora", "rf", "433", "868", "915", "long range", "uzun menzil")):
        radio = ("rfm95w_lora", "spi", "Radio link" if lang == "en" else "Telsiz bağlantı")

    def side(pid: str) -> int:
        comp = catalog.get(pid)
        if comp is None or comp.category == "communication":
            return -1  # both
        if pid in _HAND_INPUTS or (comp.category == "sensor" and kind != "remote"):
            return 0
        return 1

    comps: list[BomComponent] = []
    summaries, plans = [], []
    for n, dev in enumerate(devices):
        first = n == 0 or n < len(devices) - 1  # extra units (more nodes) are built like the first
        extras = (radio,) if radio else ()
        if first and kind == "remote" and not _has(t, ("joystick", "button", "buton", "dugme", "potans")):
            extras += (("joystick_ky023", "adc", "Steers the vehicle" if lang == "en" else "Aracı yönlendirir"),)
        if not first and kind == "remote" and not any(
                (cc := catalog.get(p)) and cc.category == "actuator" for p in _picked_ids(t)):
            extras += (("tb6612fng", "gpio", "Drives the wheel motors" if lang == "en" else "Tekerlek motorlarını sürer"),
                       ("dc_motor_tt", "power", "Wheel motor" if lang == "en" else "Tekerlek motoru"),
                       ("dc_motor_tt", "power", "Wheel motor" if lang == "en" else "Tekerlek motoru"))
        # The spec's power is the whole project's: each device decides its own from the form and its parts.
        own = (form or Constraints()).battery_powered
        handheld = first and kind == "remote" and own is not False
        dc = constraints.model_copy(update={"battery_powered": True if handheld else own})
        sub = mock_bom(description, dc, catalog, keep=lambda pid, s=0 if first else 1: side(pid) in (-1, s),
                       extra_parts=extras)
        for c in sub.components:
            iid = f"board_{dev.id}" if c.instance_id == "board" else f"{dev.id}_{c.instance_id}"
            comps.append(c.model_copy(update={"instance_id": iid, "device": dev.id}))
        summaries.append(f"{dev.name}: {len(sub.components)}")
        plans.append(f"{dev.name}: {sub.power_plan}")
    head = "Separate devices" if lang == "en" else "Ayrı cihazlar"
    note = ("Each device has its own board and power; they talk by radio, with no wire between them."
            if lang == "en" else "Her cihazın kendi kartı ve gücü var; aralarında kablo yok, telsizle haberleşirler.")
    return Bom(project_summary=f"{head} ({', '.join(summaries)})", assumptions=[note], components=comps,
               power_plan=" ".join(plans), devices=list(devices),
               connectivity=["lora"] if radio and radio[0] == "rfm95w_lora" else [])


def mock_research(spec: ProductSpec | None) -> Research:
    """Offline researcher: the spec's own inputs and outputs as must-have features, no web sources."""
    if spec is None:
        return Research()
    why = "Listed in the product spec." if detect_lang(spec.summary + " " + spec.product_type) == "en" \
        else "Ürün tanımında var."
    return Research(must_have=[Feature(feature=x, why=why) for x in spec.inputs + spec.outputs])
