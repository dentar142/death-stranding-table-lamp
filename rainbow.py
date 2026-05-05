from machine import Pin
import neopixel
import time

NUM_LEDS = 16
PINS = (0, 1, 2, 21, 22)  # XIAO ESP32-C6: D0, D1, D2, D3, D4
BRIGHTNESS = 0.3          # 0.0 ~ 1.0  亮度系数（避免供电不足/眩目）

strips = [neopixel.NeoPixel(Pin(p), NUM_LEDS) for p in PINS]


def wheel(pos):
    """0-255 -> (R,G,B) 彩虹色轮"""
    pos = pos & 255
    if pos < 85:
        r, g, b = 255 - pos * 3, pos * 3, 0
    elif pos < 170:
        pos -= 85
        r, g, b = 0, 255 - pos * 3, pos * 3
    else:
        pos -= 170
        r, g, b = pos * 3, 0, 255 - pos * 3
    return (int(r * BRIGHTNESS), int(g * BRIGHTNESS), int(b * BRIGHTNESS))


def fill_all(color):
    for s in strips:
        for i in range(NUM_LEDS):
            s[i] = color
        s.write()


def rainbow_cycle(wait_ms=20, cycles=3):
    """整体同色，色相滚动"""
    for _ in range(cycles):
        for j in range(256):
            fill_all(wheel(j))
            time.sleep_ms(wait_ms)


def rainbow_chase(wait_ms=20, cycles=2):
    """每颗灯不同色相，沿灯带流动"""
    for _ in range(cycles):
        for j in range(256):
            for s in strips:
                for i in range(NUM_LEDS):
                    s[i] = wheel((i * 256 // NUM_LEDS + j) & 255)
                s.write()
            time.sleep_ms(wait_ms)


def breath_color(color, steps=64, wait_ms=15, cycles=2):
    """单色呼吸"""
    r, g, b = color
    for _ in range(cycles):
        for k in list(range(steps)) + list(range(steps, -1, -1)):
            f = k / steps
            fill_all((int(r * f), int(g * f), int(b * f)))
            time.sleep_ms(wait_ms)


print("Start FX. Ctrl-C to stop.")
try:
    while True:
        rainbow_cycle(wait_ms=15, cycles=2)
        rainbow_chase(wait_ms=20, cycles=2)
        breath_color((135, 206, 235), cycles=2)   # 天蓝呼吸
        breath_color((255, 64, 64), cycles=2)     # 红色呼吸
        breath_color((64, 255, 96), cycles=2)     # 绿色呼吸
except KeyboardInterrupt:
    fill_all((0, 0, 0))
    print("stopped, all off")
