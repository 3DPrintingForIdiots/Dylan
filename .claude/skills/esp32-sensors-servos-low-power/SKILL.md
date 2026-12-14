---
name: esp32-sensors-servos-low-power
description: ESP32/Arduino hardware design reference — sleep modes and battery-life math (modem/light/deep sleep, hibernate, wake sources, RTC memory), measuring µA sleep current, I²C sensors and displays (AHT20, SSD1306 OLED, dual buses, pull-ups, scanner, ESP32 as I²C peripheral), and hobby servos (pulse widths, power, ESP32Servo, PCA9685). Use when designing, wiring, coding or debugging a battery-powered or sensor/display/servo ESP32 or Arduino project (e.g. Arctic Alert cooler monitor, Jarvis satellites), estimating battery life, or choosing between sleep modes.
---

# ESP32/Arduino: sensors, displays, servos & low-power design

## How to read this skill

- A link like **[LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153)** means the claim is
  **stated** in that video at that moment. The link lands at the start of the ~30 s
  caption block containing the claim.
- **(inferred)** = my own addition or interpretation, not said in the sources.
- ⚠️ = a number worth double-checking against a datasheet before you design around it.
- Sources were processed locally with `/watch`: downloaded video frames (contact
  sheets, code read off screen) + **YouTube auto-captions**. Auto-captions mangle
  names ("Seeduino Shiao" = Seeed XIAO) and sometimes numbers, so code values below
  were taken from frames where possible.

| Key | Video | Channel | Date |
|---|---|---|---|
| LP | [ESP32 Low Power Modes Explained](https://youtu.be/DYIlM0nRLT0) | DroneBot Workshop | 2026-05-24 |
| I2C | [I2C Tricks & Tips with the ESP32](https://youtu.be/G6Q_7uE9EKE) | DroneBot Workshop | 2025-08-17 |
| SV | [Mastering DC Servo Motors With ESP32 and Arduino](https://youtu.be/fzpiadiS-ns) | DroneBot Workshop | 2025-04-15 |
| AS | [#245 Deep-Sleep Current: µCurrent or CurrentRanger?](https://youtu.be/HmXfyLyN38c) | Andreas Spiess | 2018-12-08 |

---

## 1. Low-power design

### Core concepts

- ESP32 is power-hungry (lots of GPIO/peripherals, high clock, radio); it can draw
  **>240 mA** [LP 02:02](https://youtu.be/DYIlM0nRLT0?t=122).
- Internal blocks: digital peripherals (GPIO, I²C, SPI), Bluetooth, Wi-Fi (hungrier
  than BT), CPU core + memory, ULP coprocessor, RTC controller, RTC memory, RTC
  peripherals (RTC GPIO, touch, ADC, wake logic) [LP 03:04](https://youtu.be/DYIlM0nRLT0?t=184).
- **RTC memory** survives deep sleep but **not hibernate**; it's small
  [LP 03:34](https://youtu.be/DYIlM0nRLT0?t=214), [LP 04:04](https://youtu.be/DYIlM0nRLT0?t=244).

### The five modes

| Mode | What's off | Current (chip) | Wake / resume | Source |
|---|---|---|---|---|
| Active | nothing (only lever: lower clock) | ≥50 mA, up to 240 mA | — | [LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153), [LP 04:34](https://youtu.be/DYIlM0nRLT0?t=274) |
| Modem sleep | radio between DTIM beacons | 10–20 mA | CPU keeps running | [LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153), [LP 07:41](https://youtu.be/DYIlM0nRLT0?t=461) |
| Light sleep | radio off; CPU + digital periph clock-gated | 100–200 µA ⚠️ (later says ~0.8 mA) | timer, GPIO, UART, touch; **resumes on the next line**, RAM kept | [LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153), [LP 14:22](https://youtu.be/DYIlM0nRLT0?t=862) |
| Deep sleep | CPU, RAM, digital periph, radio; RTC + RTC mem on | 5–10 µA ⚠️ (later says 10–25 µA) | timer, EXT0/EXT1, touch…; **reboots into `setup()`** | [LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153), [LP 21:29](https://youtu.be/DYIlM0nRLT0?t=1289) |
| Hibernate | everything but RTC controller (even RTC oscillator, RTC mem, ULP) | <1 µA ⚠️ (later says ~2.5 µA) | **EXT0 on an RTC GPIO only — no timer**; reboots into `setup()` | [LP 02:33](https://youtu.be/DYIlM0nRLT0?t=153), [LP 27:40](https://youtu.be/DYIlM0nRLT0?t=1660), [LP 28:13](https://youtu.be/DYIlM0nRLT0?t=1693) |

⚠️ The video gives two different figures for light sleep, deep sleep and hibernate
(explainer vs. later section). Take the datasheet for your exact chip as final.
Either way, **a dev board draws far more**: the USB-serial chip, regulator and LED
dominate [LP 07:10](https://youtu.be/DYIlM0nRLT0?t=430), [LP 33:23](https://youtu.be/DYIlM0nRLT0?t=2003).

### Battery-life math (worked example)

3000 mAh 18650, active load 240 mA [LP 05:05](https://youtu.be/DYIlM0nRLT0?t=305):

| Mode | Avg current | Life | Source |
|---|---|---|---|
| Active | 240 mA | 12.5 h | [LP 05:36](https://youtu.be/DYIlM0nRLT0?t=336) |
| Modem sleep | 15 mA | ~8.3 days | [LP 05:36](https://youtu.be/DYIlM0nRLT0?t=336) |
| Light sleep | 800 µA | ~5.1 months | [LP 05:36](https://youtu.be/DYIlM0nRLT0?t=336) |
| Deep sleep | 15 µA | 22.8 years | [LP 06:09](https://youtu.be/DYIlM0nRLT0?t=369) |
| Hibernate | 2.5 µA | ~137 years | [LP 06:09](https://youtu.be/DYIlM0nRLT0?t=369) |

Formula: `hours = capacity_mAh / avg_current_mA` (the table checks out arithmetically
(inferred)). These are theoretical: peripherals add drain, and the last two exceed an
18650's shelf life [LP 06:09](https://youtu.be/DYIlM0nRLT0?t=369). For a real design,
use a duty-cycle average (inferred):
`I_avg = (I_awake·t_awake + I_sleep·t_sleep) / (t_awake + t_sleep)`, and add
regulator quiescent current and battery self-discharge.

### Procedures (Arduino IDE)

**Modem sleep**: station mode only, not AP [LP 07:41](https://youtu.be/DYIlM0nRLT0?t=461).
1. `WiFi.begin(ssid, pass)` (station mode), wait for `WL_CONNECTED`.
2. `WiFi.setSleep(true);` The radio wakes at each DTIM beacon (~100 ms, negotiated
   with the router) [LP 08:13](https://youtu.be/DYIlM0nRLT0?t=493), [LP 08:45](https://youtu.be/DYIlM0nRLT0?t=525).
3. Use for devices that need Wi-Fi but transmit occasionally [LP 08:45](https://youtu.be/DYIlM0nRLT0?t=525).
   (inferred: recent arduino-esp32 cores already enable min-modem sleep by default in
   STA mode; `setSleep(false)` is what people call to *disable* it for latency.)

**Light sleep**: configure in `loop()` each cycle [LP 16:55](https://youtu.be/DYIlM0nRLT0?t=1015).
```cpp
#include "esp_sleep.h"
#define BUTTON_PIN 33   // RTC-capable
#define SLEEP_SECS 10
esp_sleep_enable_timer_wakeup((uint64_t)SLEEP_SECS * 1000000ULL); // µs
esp_sleep_enable_gpio_wakeup();
gpio_wakeup_enable((gpio_num_t)BUTTON_PIN, GPIO_INTR_HIGH_LEVEL);
Serial.flush();                 // REQUIRED: drain UART before sleeping
esp_light_sleep_start();        // execution resumes on the next line
```
Timer is in microseconds (×1,000,000) [LP 17:25](https://youtu.be/DYIlM0nRLT0?t=1045);
wake on high level because the button is pulled down [LP 17:55](https://youtu.be/DYIlM0nRLT0?t=1075);
flush the UART before sleep [LP 17:55](https://youtu.be/DYIlM0nRLT0?t=1075); resumes with
variables intact [LP 18:25](https://youtu.be/DYIlM0nRLT0?t=1105). Multiple wake sources
may be active at once [LP 14:53](https://youtu.be/DYIlM0nRLT0?t=893). Read
`esp_sleep_get_wakeup_cause()` to branch (`ESP_SLEEP_WAKEUP_TIMER`, `…_GPIO`, `…_EXT0`, …)
[LP 16:24](https://youtu.be/DYIlM0nRLT0?t=984). Code above read from a full-resolution
frame at [LP 18:05](https://youtu.be/DYIlM0nRLT0?t=1085).

**Deep sleep**: everything lives in `setup()`; `loop()` is never reached [LP 24:33](https://youtu.be/DYIlM0nRLT0?t=1473).
```cpp
RTC_DATA_ATTR int bootCount = 0;   // survives deep sleep, NOT power loss
void setup() {
  Serial.begin(115200); delay(500);
  ++bootCount;
  // read sensor / do work here
  esp_sleep_enable_timer_wakeup((uint64_t)SLEEP_SECONDS * 1000000ULL);
  Serial.flush();
  esp_deep_sleep_start();          // does not return
}
void loop() {}
```
Code read from frames [LP 22:30](https://youtu.be/DYIlM0nRLT0?t=1350)–[LP 25:35](https://youtu.be/DYIlM0nRLT0?t=1535).
Removing power resets `bootCount` to 0 [LP 25:35](https://youtu.be/DYIlM0nRLT0?t=1535).

**Hibernate**: there is no hibernate call; it's deep sleep with three power domains
forced off [LP 30:15](https://youtu.be/DYIlM0nRLT0?t=1815), [LP 31:18](https://youtu.be/DYIlM0nRLT0?t=1878):
```cpp
#include "esp_sleep.h"
#include "driver/rtc_io.h"
#define WAKEUP_PIN GPIO_NUM_33          // must be RTC-capable
esp_sleep_enable_ext0_wakeup(WAKEUP_PIN, 1);   // 1 = wake on HIGH
esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_SLOW_MEM, ESP_PD_OPTION_OFF);
esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_FAST_MEM, ESP_PD_OPTION_OFF);
esp_sleep_pd_config(ESP_PD_DOMAIN_XTAL,         ESP_PD_OPTION_OFF);
Serial.flush();
esp_deep_sleep_start();
```
All three `esp_sleep_pd_config` calls are required [LP 28:44](https://youtu.be/DYIlM0nRLT0?t=1724).
**RTC-capable GPIOs on the original ESP32: 0, 2, 4, 12–15, 25–27, 32–39** (frame,
[LP 30:15](https://youtu.be/DYIlM0nRLT0?t=1815)). ⚠️ S2/S3/C3/C6 differ; check the pinout
(inferred).

### Reference build: reed-switch alert in deep sleep (Telegram)

Wake on a reed switch (EXT0), connect Wi-Fi, send Telegram, go back to sleep
[LP 33:53](https://youtu.be/DYIlM0nRLT0?t=2033).
1. Circuit: switch between **3.3 V and GPIO33**, **10 kΩ pull-down GPIO33→GND**
   (same for all demos, ESP32 DevKitC) [LP 09:16](https://youtu.be/DYIlM0nRLT0?t=556).
2. Libraries: **UniversalTelegramBot** (Brian Lough) + **ArduinoJson**; include
   `WiFiClientSecure` *above* the Telegram library [LP 34:55](https://youtu.be/DYIlM0nRLT0?t=2095), [LP 36:29](https://youtu.be/DYIlM0nRLT0?t=2189).
3. Telegram: message **BotFather** → `/newbot` → bot token; message an ID bot with
   `/start` → your chat ID [LP 35:58](https://youtu.be/DYIlM0nRLT0?t=2158).
4. In `setup()`: if wake cause is `ESP_SLEEP_WAKEUP_EXT0` → increment an
   `RTC_DATA_ATTR` alert count, connect Wi-Fi, `sendMessage(chatId, msg)`, then turn
   Wi-Fi off before sleeping; otherwise "first boot, no action"
   [LP 38:33](https://youtu.be/DYIlM0nRLT0?t=2313)–[LP 39:33](https://youtu.be/DYIlM0nRLT0?t=2373).
   The demo code calls `secureClient.setInsecure()` (frame, [LP 39:03](https://youtu.be/DYIlM0nRLT0?t=2343));
   (inferred) that skips TLS certificate checks, which is fine for a hobby alert but
   worth knowing.
5. Reed switch type: normally-open closes near a magnet; for a door/lid you may
   want the opposite sense so "lid open" = magnet away [LP 40:34](https://youtu.be/DYIlM0nRLT0?t=2434), [LP 41:05](https://youtu.be/DYIlM0nRLT0?t=2465).
   (inferred: with EXT0 you can also wake on LOW (`…ext0_wakeup(pin, 0)`) to match a
   closed-at-rest switch, which avoids current through the pull resistor while the
   lid is shut.)
6. For a permanent build, use a small module (he suggests a Seeed XIAO) in an
   enclosure with a battery [LP 42:05](https://youtu.be/DYIlM0nRLT0?t=2525).

### Measuring sleep current (AS)

- **Burden voltage**: an ammeter is a shunt resistor plus a voltmeter, and the shunt
  drops voltage the DUT loses. Fluke mA range = 2 Ω; at 500 mA that's 1 V, so the
  ESP32 sees 2.3 V and **browns out** [AS 02:38](https://youtu.be/HmXfyLyN38c?t=158), [AS 03:11](https://youtu.be/HmXfyLyN38c?t=191).
- The scale problem: Wi-Fi peak ~530 mA vs deep sleep ~5 µA, a 1:100,000 range
  [AS 01:34](https://youtu.be/HmXfyLyN38c?t=94), [AS 02:05](https://youtu.be/HmXfyLyN38c?t=125).
- **µCurrent Gold** (EEVblog, ~$80 in 2018): 10 mΩ shunt + ×100 op-amp gain →
  5 mV burden at 500 mA [AS 03:42](https://youtu.be/HmXfyLyN38c?t=222). Its µA range
  uses 10 Ω (fine for 5 µA), but 10 Ω × 500 mA = 5 V, so **the ESP32 resets on wake**
  unless you switch ranges by hand [AS 05:47](https://youtu.be/HmXfyLyN38c?t=347), [AS 06:47](https://youtu.be/HmXfyLyN38c?t=407).
  No display; outputs to DMM/scope (noisy banana leads) [AS 06:17](https://youtu.be/HmXfyLyN38c?t=377).
- **CurrentRanger** (LowPowerLab, ~$120 in 2018): same analog idea plus an MCU that
  **auto-ranges** fast enough that the ESP32 doesn't crash [AS 08:21](https://youtu.be/HmXfyLyN38c?t=501), [AS 12:58](https://youtu.be/HmXfyLyN38c?t=778).
  Shows a false spike at range switches [AS 08:52](https://youtu.be/HmXfyLyN38c?t=532).
  Has LiPo + auto-off, an optional OLED, and a bias (±) mode [AS 09:54](https://youtu.be/HmXfyLyN38c?t=594), [AS 10:55](https://youtu.be/HmXfyLyN38c?t=655), [AS 11:25](https://youtu.be/HmXfyLyN38c?t=685).
  Spiess removed the nA range from auto-ranging in firmware [AS 09:54](https://youtu.be/HmXfyLyN38c?t=594).
- Both read close to a Keysight N6705 reference (113 vs 110 mA); very short peaks read
  low (500+ → 440 mA) but carry little energy [AS 04:42](https://youtu.be/HmXfyLyN38c?t=282), [AS 12:58](https://youtu.be/HmXfyLyN38c?t=778).
- Watch for **ground loops** with a scope; don't use the CurrentRanger's USB while
  measuring; he used a USB isolator [AS 14:00](https://youtu.be/HmXfyLyN38c?t=840).
- A USB inline meter (0.1 A resolution) only shows the wake spikes, not sleep current
  [LP 11:50](https://youtu.be/DYIlM0nRLT0?t=710).
- (inferred) The video is from 2018; check current CurrentRanger availability and
  alternatives (e.g. the Nordic Power Profiler Kit II) before buying.

---

## 2. I²C sensors and displays

### Core concepts

- Two signal wires (SDA data, SCL clock from the controller) + power + ground; one
  controller, peripherals have unique **7- or 10-bit** addresses; duplicates are not
  allowed, except identical output-only displays showing the same thing
  [I2C 01:32](https://youtu.be/G6Q_7uE9EKE?t=92), [I2C 02:33](https://youtu.be/G6Q_7uE9EKE?t=153).
- Open-drain bus, so **pull-ups are required**. Pull-ups on breakout boards add in
  parallel [I2C 02:33](https://youtu.be/G6Q_7uE9EKE?t=153), [I2C 03:03](https://youtu.be/G6Q_7uE9EKE?t=183).
- 3.3 V and 5 V devices need a level shifter, **bidirectional at least on SDA**;
  never mix logic levels without one [I2C 03:33](https://youtu.be/G6Q_7uE9EKE?t=213).
- Clock stretching (peripheral holds SCL low) isn't supported by every controller
  [I2C 05:04](https://youtu.be/G6Q_7uE9EKE?t=304).

| Mode | Clock | Notes (slide, [I2C 05:21](https://youtu.be/G6Q_7uE9EKE?t=321)) |
|---|---|---|
| Standard | 100 kHz | most widely supported; max cable ~2 m [I2C 05:34](https://youtu.be/G6Q_7uE9EKE?t=334) |
| Fast | 400 kHz | max cable ~1 m [I2C 05:34](https://youtu.be/G6Q_7uE9EKE?t=334) |
| Fast-mode Plus | 1 MHz | needs special support / stronger pull-ups |
| High-speed | 3.4 MHz | **not supported by ESP32** |
| Ultra-fast | 5 MHz | write-only, not standard MCU toolchains |

- ESP32 (in the video's terms) uses standard and fast mode [I2C 05:04](https://youtu.be/G6Q_7uE9EKE?t=304).
  **4.7 kΩ** is the usual pull-up for both [I2C 05:34](https://youtu.be/G6Q_7uE9EKE?t=334).
  ⚠️ The cable lengths are rules of thumb; the real limit is bus capacitance
  (400 pF by spec) (inferred).
- ESP32s have **two I²C controllers**. In Arduino, `Wire` = `TwoWire(0)` (controller 0),
  `Wire1` = `TwoWire(1)` [I2C 06:06](https://youtu.be/G6Q_7uE9EKE?t=366), [I2C 09:11](https://youtu.be/G6Q_7uE9EKE?t=551).
- **ESP32-C6**: one standard bus (controller *or* peripheral) + one **low-power I²C,
  controller only, fixed on GPIO6 (SDA)/GPIO7 (SCL)**. The LP power-saving features
  need ESP-IDF [I2C 07:06](https://youtu.be/G6Q_7uE9EKE?t=426), [I2C 21:00](https://youtu.be/G6Q_7uE9EKE?t=1260).

### Procedure: AHT20 + SSD1306 OLED on one bus (ESP32-C6 DevKitC-1)

1. Wire: **GPIO4 → SDA, GPIO5 → SCL**, 3.3 V → VIN/VCC, GND → GND, for both the
   Adafruit AHT20 and the OLED [I2C 07:37](https://youtu.be/G6Q_7uE9EKE?t=457), [I2C 08:08](https://youtu.be/G6Q_7uE9EKE?t=488).
2. Scan first: loop addresses 1–127, `beginTransmission(a)` / `endTransmission()==0`
   → found. Expect **0x38 = AHT20**, **0x3C = OLED** [I2C 14:19](https://youtu.be/G6Q_7uE9EKE?t=859), [I2C 15:21](https://youtu.be/G6Q_7uE9EKE?t=921).
3. No external pull-ups needed here: each board has 10 kΩ → ~5 kΩ combined.
   Too many boards drive it too low; cut the pull-up jumper on extras
   [I2C 17:56](https://youtu.be/G6Q_7uE9EKE?t=1076), [I2C 18:27](https://youtu.be/G6Q_7uE9EKE?t=1107).
4. Libraries (Library Manager): `Adafruit_AHTX0`, `Adafruit_GFX`, `Adafruit_SSD1306`
   (frame [I2C 16:04](https://youtu.be/G6Q_7uE9EKE?t=964)). OLED 128×64; the
   yellow top band is the title area, so only clear the blue area on update
   [I2C 16:53](https://youtu.be/G6Q_7uE9EKE?t=1013), [I2C 16:23](https://youtu.be/G6Q_7uE9EKE?t=983).
   Loop delay 2 s [I2C 17:24](https://youtu.be/G6Q_7uE9EKE?t=1044).

**AHT20 raw protocol** (no library), address 0x38, fixed [I2C 10:43](https://youtu.be/G6Q_7uE9EKE?t=643):

| Step | Bytes | Wait | Source |
|---|---|---|---|
| Soft reset | `0xBA` | ~20 ms | [I2C 11:15](https://youtu.be/G6Q_7uE9EKE?t=675), frame 11:57 |
| Init / calibrate | `0xBE 0x08 0x00` | 10 ms | frame [I2C 10:18](https://youtu.be/G6Q_7uE9EKE?t=618) |
| Trigger measurement | `0xAC 0x33 0x00` | 80 ms | [I2C 12:15](https://youtu.be/G6Q_7uE9EKE?t=735) |
| Read | 6 bytes: byte0 = status (bit 7 = busy), bytes 1–3 humidity, 3–5 temperature (20-bit each) | — | frames [I2C 10:18](https://youtu.be/G6Q_7uE9EKE?t=618), [I2C 12:46](https://youtu.be/G6Q_7uE9EKE?t=766) |

Conversion: `RH% = raw_h × 100 / 1048576`, `T°C = raw_t × 200 / 1048576 − 50`
(2²⁰ = 1048576) (frame [I2C 10:18](https://youtu.be/G6Q_7uE9EKE?t=618), [I2C 12:46](https://youtu.be/G6Q_7uE9EKE?t=766)).

### Procedure: two devices with the same address → second bus

1. Put the second OLED on **GPIO6/GPIO7** (C6 LP bus) [I2C 19:27](https://youtu.be/G6Q_7uE9EKE?t=1167).
2. `TwoWire bus0(0), bus1(1);` → `bus0.begin(4,5,100000); bus1.begin(6,7,100000);`
   (last arg = clock, 100 kHz) and give each `Adafruit_SSD1306` its own `&busN`
   [I2C 21:31](https://youtu.be/G6Q_7uE9EKE?t=1291), [I2C 22:03](https://youtu.be/G6Q_7uE9EKE?t=1323).
3. Alternative: an I²C multiplexer gives up to 8 buses [I2C 24:06](https://youtu.be/G6Q_7uE9EKE?t=1446)
   (inferred: e.g. TCA9548A).

### Procedure: ESP32 as a custom I²C peripheral

1. Peripheral = Seeed XIAO ESP32-S3 at address **0x2A**; controller = ESP32-C6
   (at the time, C6 peripheral mode was ESP-IDF only in Arduino ⚠️ may have changed)
   [I2C 25:38](https://youtu.be/G6Q_7uE9EKE?t=1538), [I2C 26:39](https://youtu.be/G6Q_7uE9EKE?t=1599).
2. Sensor: 10 kΩ linear pot on XIAO D0/A0; XIAO D4 (SDA) → C6 GPIO4, D5 (SCL) →
   GPIO5; **4.7 kΩ pull-ups to 3.3 V on both lines; common ground** ("don't forget
   it") [I2C 27:11](https://youtu.be/G6Q_7uE9EKE?t=1631)–[I2C 28:12](https://youtu.be/G6Q_7uE9EKE?t=1692).
3. Peripheral code: `Wire.begin(0x2A)` (an address makes it a peripheral);
   `Wire.onRequest(handler)` writes the latest byte; `Wire.onReceive` for incoming
   data; average 8 ADC reads and map to 0–255 [I2C 29:13](https://youtu.be/G6Q_7uE9EKE?t=1753), [I2C 30:14](https://youtu.be/G6Q_7uE9EKE?t=1814).
4. Controller: `Wire.begin(SDA,SCL)`, `Wire.setClock(100000)` (try 400 kHz with short
   wires), `Wire.requestFrom(0x2A, 1)` → `Wire.read()` [I2C 31:47](https://youtu.be/G6Q_7uE9EKE?t=1907), [I2C 32:18](https://youtu.be/G6Q_7uE9EKE?t=1938).
5. Use any address under 127 that's free; he picked 0x2A as uncommon [I2C 28:42](https://youtu.be/G6Q_7uE9EKE?t=1722).

---

## 3. Servos

### Core concepts

- Types: standard **180°**, wide-range **270°** (same signal), **continuous rotation**
  (no pot; pulse sets speed/direction) [SV 02:08](https://youtu.be/fzpiadiS-ns?t=128).
- Inside: DC motor → gear train → output shaft + position pot → control board →
  3-wire lead [SV 02:40](https://youtu.be/fzpiadiS-ns?t=160).
- Wires: **signal = orange/yellow/white/blue, + = red, GND = brown/black**
  [SV 03:42](https://youtu.be/fzpiadiS-ns?t=222).
- Supply: most common **6 V**, **7.4 V** for larger servos; ⚠️ the caption says
  "4.8 to up to 60 V", probably a mis-hearing; check the spec sheet. Control signal
  3–5.5 V, so 3.3 V logic works [SV 04:12](https://youtu.be/fzpiadiS-ns?t=252).
- **Analog vs digital**: analog = cheaper, lower power, quiet at rest, drives its
  motor at 50 Hz; digital = faster, better holding, smaller dead band, higher power,
  can whine, drives its motor at ~330–600 Hz. **The control signal is the same
  50 Hz for both** [SV 04:12](https://youtu.be/fzpiadiS-ns?t=252)–[SV 05:46](https://youtu.be/fzpiadiS-ns?t=346), [SV 07:49](https://youtu.be/fzpiadiS-ns?t=469).

### Pulse widths (50 Hz → 20 ms period)

| Pulse | 180° servo | Continuous | Source |
|---|---|---|---|
| 0.5 ms | −90° | full speed CCW | [SV 08:21](https://youtu.be/fzpiadiS-ns?t=501), [SV 09:24](https://youtu.be/fzpiadiS-ns?t=564) |
| 1.5 ms | 0° (center) | stop | same |
| 2.5 ms | +90° | full speed CW | same |

Ends vary by servo: top 2–2.6 ms, bottom ⚠️ ~0.4–1 ms (caption garbled), so check the
spec sheet; center is almost always 1.5 ms [SV 08:21](https://youtu.be/fzpiadiS-ns?t=501), [SV 08:53](https://youtu.be/fzpiadiS-ns?t=533).
A 270° servo uses the same pulses, so the µs-per-degree ratio differs [SV 08:53](https://youtu.be/fzpiadiS-ns?t=533).

### Selecting a servo (spec-sheet checklist)

- Size: micro/nano, standard, giant. Gears: plastic, nylon, metal. Brushed vs
  brushless motor; bearings vs bushings [SV 09:55](https://youtu.be/fzpiadiS-ns?t=595).
- **Torque in kg·cm**: a 5 kg·cm servo lifts 5 kg at 1 cm. Continuous < peak < stall
  [SV 10:26](https://youtu.be/fzpiadiS-ns?t=626), [SV 10:57](https://youtu.be/fzpiadiS-ns?t=657).
  Examples: MG90 (metal-gear micro) / SG90 (plastic); 25 kg·cm digital standard;
  60 kg·cm jumbo [SV 14:32](https://youtu.be/fzpiadiS-ns?t=872), [SV 15:04](https://youtu.be/fzpiadiS-ns?t=904).
- More voltage gives more torque; never exceed the rated range [SV 11:28](https://youtu.be/fzpiadiS-ns?t=688).
- Currents: standing (idle), running (no load), stall. **Size the supply for the
  stall current** [SV 11:58](https://youtu.be/fzpiadiS-ns?t=718).
- Dead band (µs or °), speed (s per 60°), operating travel (°) [SV 11:58](https://youtu.be/fzpiadiS-ns?t=718), [SV 12:29](https://youtu.be/fzpiadiS-ns?t=749).
- Programmable digital servos (brand programmer/USB dongle): dead band, span,
  direction, center, speed, **failsafe position**, holding torque [SV 13:00](https://youtu.be/fzpiadiS-ns?t=780)–[SV 14:02](https://youtu.be/fzpiadiS-ns?t=842).
- Horns: e.g. "18T" = 18 teeth; spline standards vary by brand, so keep spares
  [SV 17:06](https://youtu.be/fzpiadiS-ns?t=1026). Keep extension leads short,
  because the signal line picks up noise [SV 18:39](https://youtu.be/fzpiadiS-ns?t=1119).
  A dial-in **pulse-width servo tester** (his: 800–2200 µs) is cheap and accurate for
  centering [SV 19:10](https://youtu.be/fzpiadiS-ns?t=1150).

### Procedure: Arduino Uno

1. **Separate servo supply** (he uses 4×AA ≈ 6 V); **never power servos from the
   Arduino 5 V** (noise + sag); **tie grounds together** [SV 20:42](https://youtu.be/fzpiadiS-ns?t=1242), [SV 22:13](https://youtu.be/fzpiadiS-ns?t=1333).
2. Signal on a PWM (~) pin, e.g. **pin 9**; Uno has 6 PWM pins, so up to 6 servos
   [SV 21:43](https://youtu.be/fzpiadiS-ns?t=1303), [SV 24:17](https://youtu.be/fzpiadiS-ns?t=1457).
3. `#include <Servo.h>`; `myServo.attach(9)`; sweep with `write(pos)` + `delay(15)`
   (frame [SV 24:17](https://youtu.be/fzpiadiS-ns?t=1457)).
4. Defaults: **1000–2000 µs, 0–180°**. Override with
   `attach(pin, minUs, maxUs[, defaultAngle])`, e.g. `attach(9, 500, 2500)`; or drive
   directly with `writeMicroseconds()`; `detach()` stops the signal
   [SV 25:18](https://youtu.be/fzpiadiS-ns?t=1518)–[SV 26:20](https://youtu.be/fzpiadiS-ns?t=1580).
5. Servo.h uses hardware timers, so it **conflicts with `tone()`** and other
   timer-based libraries [SV 26:50](https://youtu.be/fzpiadiS-ns?t=1610).

### Procedure: ESP32 (ESP32Servo library)

```cpp
#include <ESP32Servo.h>        // Library Manager: "ESP32Servo" (madhephaestus), v3.0.6 in video
Servo myservo;
const int servoPin = 8;        // XIAO ESP32-S3 pin D9 = GPIO8 — use GPIO numbers
void setup() {
  ESP32PWM::allocateTimer(0); ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2); ESP32PWM::allocateTimer(3);
  myservo.setPeriodHertz(50);
  myservo.attach(servoPin, 500, 2400);   // min/max µs
}
```
From frames/speech [SV 29:22](https://youtu.be/fzpiadiS-ns?t=1762), [SV 29:52](https://youtu.be/fzpiadiS-ns?t=1792), frame 30:12.
Nearly every ESP32 GPIO can do PWM; the library drives **up to 16 servos**
[SV 30:52](https://youtu.be/fzpiadiS-ns?t=1852).

Other ESP32 servo libraries [SV 31:53](https://youtu.be/fzpiadiS-ns?t=1913)–[SV 33:55](https://youtu.be/fzpiadiS-ns?t=2035):
- **ServoEasing** (ArminJo): ease-in/out curves (linear, quadratic, cubic, quartic,
  sine, circular, bounce); works with PCA9685.
- **ESP32_ISR_Servo**: interrupt timers, fewer timer conflicts.
- **ServoESP32 / ESP32ServoController** (RoboticsBrno): uses the **MCPWM** peripheral;
  exact timing.

### Procedure: PCA9685 16-channel driver

Facts [SV 35:25](https://youtu.be/fzpiadiS-ns?t=2125)–[SV 41:39](https://youtu.be/fzpiadiS-ns?t=2499):
- 16 ch, **12-bit (4096 ticks/period)**, I²C, output **24 Hz–1.5 kHz**; logic VCC
  **2.3–5.5 V**, inputs 5 V-tolerant.
- **OE** (output enable) is active-low (default enabled); pull it high to disable
  all outputs at once.
- Address: 6 solder jumpers, default **0x40**, up to **62** boards; all-call **0x70**
  must be enabled in MODE1.
- Servo power: terminal block has reverse-polarity MOSFET protection; the **V+ header
  pin does not**. The terminal is "rated 6 V" but isn't connected to the chip, so a
  higher servo voltage works ⚠️ (check your board's capacitor voltage rating (inferred)).
- Each output has a **220 Ω series resistor** (it's an LED driver at heart).
- Internal **25 MHz oscillator**, which is not exact; the prescale for 50 Hz ≈ **121**
  (`round(25e6 / (4096·50)) − 1`), so you may need to trim it.
- Don't chain **V+** between boards that need different servo voltages (e.g. 6 V vs
  7.4 V banks).

Build [SV 42:39](https://youtu.be/fzpiadiS-ns?t=2559)–[SV 48:15](https://youtu.be/fzpiadiS-ns?t=2895):
1. Bulk cap: **~100 µF per servo** → 1500–2200 µF for all 16.
2. The power connector only takes **≤20 AWG**. For high-current servos, use the board
   for **signal only** and feed servo power from a separate bus/bus bar (also lets
   you mix voltages).
3. Wiring (XIAO ESP32-S3): GND–GND, 3.3 V → VCC, **D4 → SDA, D5 → SCL, D9 → OE**,
   6 V to servo terminal.
4. Library: **Adafruit PWM Servo Driver**.
```cpp
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver();   // 0x40 default
#define SERVO_MIN 150   // ticks (of 4096), NOT µs
#define SERVO_MAX 600
void setup() { pwm.begin(); pwm.setPWMFreq(50); delay(10); }
void setServoAngle(uint8_t ch, int angle) {
  int pulse = map(angle, 0, 180, SERVO_MIN, SERVO_MAX);
  pwm.setPWM(ch, 0, pulse);    // on at tick 0, off at tick 'pulse'
}
```
Values from frames [SV 46:30](https://youtu.be/fzpiadiS-ns?t=2790), [SV 47:13](https://youtu.be/fzpiadiS-ns?t=2833).
The sweep uses `delay(50)`. The speech says "microseconds", but the frame shows
`delay(50)`, which is ms.
⚠️ (inferred math) At 50 Hz one tick ≈ 4.88 µs, so 150 ticks ≈ 0.73 ms and **600 ticks
≈ 2.93 ms**, which is past the usual 2.5 ms end. Calibrate per servo
(`ticks = µs / 4.88`) or a servo may buzz against its end stop.

### Troubleshooting [SV 50:20](https://youtu.be/fzpiadiS-ns?t=3020)–[SV 55:29](https://youtu.be/fzpiadiS-ns?t=3329)

| Symptom | Fix |
|---|---|
| Resets, brownouts, erratic moves | Dedicated supply sized for **total stall current**; common ground; filter caps; for high-torque digital servos (often ~8 V) upgrade supply or program torque limits |
| Wrong position / doesn't reach ends | Confirm PWM frequency (usually 50 Hz) and pulse range from the spec sheet; set library min/max |
| Jitter (esp. analog, light load) | Analog servos are sensitive to supply ripple; stabilize power or switch to digital |
| Random twitching | Shorter or shielded signal leads; keep away from DC motors; ferrite cores near the servo (one or two turns); 50 Hz mains (and 60 Hz) can couple in |
| Ground-loop noise | Common ground; distribute power via a bus bar |

---

## Common mistakes (all sources)

1. Forgetting `Serial.flush()` before `esp_light_sleep_start()`/`esp_deep_sleep_start()` [LP 17:55](https://youtu.be/DYIlM0nRLT0?t=1075).
2. Expecting deep sleep to resume where it left off: it restarts `setup()`, so keep
   state in `RTC_DATA_ATTR` [LP 21:29](https://youtu.be/DYIlM0nRLT0?t=1289).
3. Expecting `RTC_DATA_ATTR` or a timer wake in **hibernate**: neither exists there [LP 28:13](https://youtu.be/DYIlM0nRLT0?t=1693).
4. Using a non-RTC GPIO for EXT0 wake [LP 28:13](https://youtu.be/DYIlM0nRLT0?t=1693).
5. Judging sleep current on a dev board or USB meter: the regulator/USB chip/LED swamp it [LP 07:10](https://youtu.be/DYIlM0nRLT0?t=430).
6. Measuring with a multimeter's mA/µA range in series: burden voltage browns out
   the ESP32 at Wi-Fi wake [AS 03:11](https://youtu.be/HmXfyLyN38c?t=191).
7. Stacking breakout boards that each have pull-ups until the bus is too stiff [I2C 18:27](https://youtu.be/G6Q_7uE9EKE?t=1107).
8. Mixing 3.3 V and 5 V I²C devices without a bidirectional shifter [I2C 03:33](https://youtu.be/G6Q_7uE9EKE?t=213).
9. Forgetting the common ground between boards [I2C 28:12](https://youtu.be/G6Q_7uE9EKE?t=1692), [SV 22:13](https://youtu.be/fzpiadiS-ns?t=1333).
10. Powering servos from the MCU's 5 V pin [SV 20:42](https://youtu.be/fzpiadiS-ns?t=1242).
11. Using Arduino pin labels instead of GPIO numbers on XIAO-style boards (D9 = GPIO8) [SV 29:22](https://youtu.be/fzpiadiS-ns?t=1762).
12. Treating PCA9685 `SERVO_MIN/MAX` as microseconds (they're ticks) [SV 46:43](https://youtu.be/fzpiadiS-ns?t=2803).

## Applying this to my projects (inferred)

- **Arctic Alert (cooler monitor)**: deep sleep with a timer wake to read an AHT20
  (or a waterproof probe) plus an EXT0 lid reed switch; Wi-Fi alert only on threshold
  or lid events; `RTC_DATA_ATTR` for last reading/alert count. Use a bare module or
  low-quiescent board, not a DevKit, and verify with a CurrentRanger-type meter.
  Cold matters: Li-ion loses capacity in the cold and **must not be charged below
  0 °C**; budget for that, and check the AHT20's rated range for your temps.
- **Jarvis satellites**: always-listening voice nodes can't deep-sleep; modem sleep
  is the most you can do, and they're likely mains/USB powered. The I²C (OLED status,
  sensors) and servo sections apply directly.

## Numbers to double-check before relying on them

- Light/deep/hibernate currents (two conflicting sets in LP: 100–200 µA vs 0.8 mA;
  5–10 vs 10–25 µA; <1 vs 2.5 µA) → use the datasheet for your chip.
- Servo voltage range "4.8–60 V" and bottom pulse "~0.4 ms" (caption-garbled) [SV 04:12](https://youtu.be/fzpiadiS-ns?t=252), [SV 08:21](https://youtu.be/fzpiadiS-ns?t=501).
- PCA9685 `SERVO_MAX 600` ≈ 2.93 ms (past 2.5 ms).
- PCA9685 servo terminal above 6 V.
- I²C cable lengths (2 m / 1 m).
- ESP32-C6 I²C-peripheral support in Arduino (true as of Aug 2025; may have changed).
- 2018 prices for the µCurrent Gold (~$80) / CurrentRanger (~$120).
