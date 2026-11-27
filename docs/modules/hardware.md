# Hardware

Not part of the MVP.

| Part | Use | Check before use |
| --- | --- | --- |
| ESP32 dev board | Collect and publish | 3.3 V inputs |
| RC522 | Demo RFID; proxy for UHF or ANPR | 3.3 V supply, duplicate reads |
| JSN-SR04T | Berth distance on scale model | Echo voltage; level conditioning |
| MPU6050 | Vibration | Mounting, sampling method |
| DS18B20 | Temperature | Pull-up resistor |
| ACS712 | Current | Output range; scale to ESP32 limits; rating |
| NEO-6M | Location | Indoor mock fallback |
| SX1262 | LoRa fallback, 865–867 MHz | Receiver, duty limits, current radio rules |

## Stages

1. Synthetic publisher.
2. ESP32 with RC522: each tag read appears once.
3. Other sensors: power, wiring, voltage and calibration verified.
4. LoRa with receiver: sequence numbers, buffer limit and replay verified.

## Firmware requirements

Persist sequence and recent command IDs as needed, synchronize time, reconnect with backoff, report offline state, and keep credentials out of source control.

Prototype parts do not establish production suitability. A bill of materials, power design, enclosures and gate relay specification are still missing.
