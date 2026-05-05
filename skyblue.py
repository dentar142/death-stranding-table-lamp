from machine import Pin
import neopixel

NUM_LEDS = 16
PINS = (0, 1, 2, 21, 22)  # XIAO ESP32-C6: D0, D1, D2, D3, D4
SKY_BLUE = (135, 206, 235)  # R, G, B

strips = [neopixel.NeoPixel(Pin(p), NUM_LEDS) for p in PINS]

for strip in strips:
    for i in range(NUM_LEDS):
        strip[i] = SKY_BLUE
    strip.write()

print("5 strips x {} LEDs lit sky blue".format(NUM_LEDS))
