# Death Stranding Table Lamp · MicroPython 固件

XIAO ESP32-C6 + 5 条 × 16 颗 WS2812 (D0~D4，**RGB 字节序**)。
始终在线 BLE 控制 + Wi-Fi/MQTT 远程控制双通道。

> 📌 **当前状态、未解决问题、历史决策**：见 [STATUS.md](./STATUS.md)

## 文件
| 文件 | 说明 |
|------|------|
| `main.py` | 板子主程序（BLE 常驻 + Wi-Fi/MQTT + 灯效） |
| `provisioner.html` | 单文件手机控制页（Web Bluetooth） |
| `STATUS.md` | 项目状态、设备身份、未解决问题、历史决策 |
| `rainbow.py`, `skyblue.py` | 早期裸测试脚本（备份） |
| `code.ino` | 原始 nRF52 Arduino 代码（不适用于 ESP32-C6） |

## 一次性部署

### 1. 装 MQTT 库（仅首次）
```bash
mpremote connect COM7 mip install umqtt.simple
```

### 2. 上传主程序
```bash
mpremote connect COM7 cp main.py :main.py
mpremote connect COM7 reset
```

### 3. 串口应该看到
```
=== DSLamp-XXXXXX ===
MQTT cmd  : lamp/XXXXXX/cmd
MQTT state: lamp/XXXXXX/state
BLE advertising: DSLamp-XXXXXX
```

## 手机配网

1. **Android Chrome** 或 **iOS Bluefy** 浏览器打开 `provisioner.html`
2. 点「蓝牙连接灯」→ 选 `DSLamp-XXXXXX`
3. 「Wi-Fi 配网」填 SSID（**必须 2.4G**）+ 密码 → 「保存并连接」
4. 等几秒，「设备状态」显示 `Wi-Fi ON / MQTT ON`

## MQTT 远程控制

任意 MQTT 客户端连 `broker.hivemq.com:1883`，发布 JSON 到 `lamp/XXXXXX/cmd`：

```json
{"power": true, "color": [135, 206, 235], "brightness": 0.5, "effect": "static"}
{"effect": "rainbow_cycle"}
{"power": false}
```

订阅 `lamp/XXXXXX/state` 看实时状态（retain，新订阅者立即拿最新）。

### ⚠️ 公共 broker 不安全
`broker.hivemq.com` 任何人能订阅你的 topic 控制灯，**长期请换 HiveMQ Cloud 免费版**：
- 改 `main.py` 顶部 `MQTT_BROKER` / `MQTT_PORT`
- `setup_mqtt()` 里给 `MQTTClient(...)` 加 `user=` / `password=`

## 命令协议

| 字段 | 类型 | 说明 |
|------|------|------|
| `power` | bool | 开/关 |
| `color` | `[r,g,b]` | 0-255 |
| `brightness` | float | 0.0 ~ 1.0 |
| `effect` | string | `static` / `rainbow_cycle` / `rainbow_chase` / `breath` / `off` |
| `wifi` | `{ssid, password}` | 切 Wi-Fi（不重启） |
| `clear_wifi` | true | 清凭证 |
| `reboot` | true | 重启 |

## 关键配置（`main.py` 顶部）

```python
NUM_LEDS = 16
PINS = (0, 1, 2, 21, 22)              # XIAO ESP32-C6 D0~D4
DEFAULT_BRIGHTNESS = 0.3
LED_ORDER = "RGB"                      # 实测此灯带是 RGB；可选 GRB/BGR/GBR/BRG/RBG
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
```

## 恢复出厂

开机时按住 **B 键(BOOT)** 5 秒 → 清 Wi-Fi → 进入纯 BLE 模式。
也可通过 BLE/MQTT 发 `{"clear_wifi": true}`。

## 故障排查

| 现象 | 处理 |
|------|------|
| 网页扫不到 `DSLamp-XXX` | 板子没启动 / BLE 未启用，看串口 |
| Wi-Fi 一直 OFF | SSID 错 / 5G 网络（C6 不支持 5G） |
| MQTT 一直 OFF | 路由器禁出站 1883 |
| 颜色错乱 | 见 STATUS.md「未解决问题」节 |
| 颜色偏（如红绿互换） | `LED_ORDER` 调成其他顺序 |
| USB 串口偶发断连 | C6 USB CDC 在重负载下不稳，复位即可 |
