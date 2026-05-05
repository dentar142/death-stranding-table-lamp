# Project Status — Death Stranding 台灯（MicroPython 改造）

最后更新：2026-05-03

## 硬件
- **MCU**: Seeed XIAO ESP32-C6（Wi-Fi 6 2.4G + BLE 5）
- **LED**: 5 条 × 16 颗 WS2812（共 80 颗），数据线接 D0/D1/D2/D3/D4 (GPIO 0/1/2/21/22)
- **LED 字节序**: **RGB**（实测，不是常见的 GRB）
- **供电**: 独立 5V / 3A 电源给灯带；ESP32 USB 供电；GND 共地
- **复位键**: B 键（GPIO9）开机长按 5s = 清 Wi-Fi 凭证

## 固件栈
- MicroPython **v1.24.0-preview** (ESP32C6 build, 2024-10-09)
- 已装库：`umqtt.simple` (mip 安装)
- 烧录命令记录：
  ```
  python -m esptool --chip esp32c6 --port COM7 erase_flash
  python -m esptool --chip esp32c6 --port COM7 --baud 460800 write_flash 0x0 ESP32_GENERIC_C6-*.bin
  mpremote connect COM7 mip install umqtt.simple
  ```

## 文件清单（`code/`）

| 文件 | 用途 | 状态 |
|------|------|------|
| `main.py` | 主固件：BLE 常驻 + Wi-Fi/MQTT 双通道 + 5 种灯效 | 当前生产版本 |
| `provisioner.html` | 单文件网页控制器（Web Bluetooth） | 当前生产版本 |
| `README.md` | 部署/使用说明 | 已更新 |
| `rainbow.py` | 早期独立彩虹脚本（无 BLE/MQTT） | 备份 |
| `skyblue.py` | 早期单色测试脚本 | 备份 |
| `code.ino` | 原始 nRF52 Arduino 工程（与 ESP32-C6 无关） | 仅供参考 |

## 设备身份
- 板子 MAC 后 6 位：**FFFE14**
- BLE 名：`DSLamp-FFFE14`
- MQTT topic：
  - 命令：`lamp/FFFE14/cmd`
  - 状态：`lamp/FFFE14/state`（带 retain）

## 通信协议（BLE 写 CMD char 与 MQTT publish 共用）

```json
// 控制
{"power": true, "color": [r,g,b], "brightness": 0~1, "effect": "static|rainbow_cycle|rainbow_chase|breath|off"}
// 配网
{"wifi": {"ssid": "...", "password": "..."}}
// 维护
{"clear_wifi": true}
{"reboot": true}
```

BLE GATT：
- Service `4f4f4d43-4c41-4d50-0001-000000000000`
- Char CMD `…0001`（write）
- Char STATE `…0002`（read + notify）

## 完成情况

| 项 | 状态 | 备注 |
|---|---|---|
| MicroPython 烧录 | ✅ | v1.24-preview |
| WS2812 驱动 + 5 条全亮 | ✅ | RGB 字节序修复完成 |
| 直接 `mpremote exec` 设色测试 | ✅ | RED/GREEN/BLUE/WHITE 视觉验证通过 |
| 彩虹/呼吸/纯色等效果 | ✅ | 渲染逻辑完成 |
| BLE 常驻广播 | ✅ | `DSLamp-FFFE14` |
| 单文件网页配网 + 控制 | ✅ | Web Bluetooth (Android Chrome / iOS Bluefy) |
| Wi-Fi 非阻塞状态机 | ✅ | 重构后 Wi-Fi 失败不影响 BLE |
| Wi-Fi 实际连接 | ✅ | 已成功接入 `watermelon_2.4G` (192.168.3.174) |
| MQTT 端到端 | ⚠️ 未验证 | broker.hivemq.com:1883 公测，未做发布订阅联调 |
| **HTML 控制颜色显示** | ❌ **未解决** | 用户报告：HTML 设红色显示成"白色到天蓝" |

## ⚠️ 未解决问题：HTML 控制颜色错乱

### 现象
- HTML 点「红」预设（`#ff6464` = RGB(255,100,100)）→ 灯实际显示"白到天蓝"
- 同样的 RGB 值通过 `mpremote exec` 直接设置 → 颜色正确

### 已排除
- ❌ LED 字节序错误（已修复 GRB→RGB 并验证）
- ❌ 供电不足（独立 5V/3A）
- ❌ ORDER 类属性未生效（已 probe 验证）

### 怀疑方向
- BLE write 是否真到达 `handle_cmd`（监听到 Wi-Fi 重连日志，但 USB CDC 中断没抓到 cmd 接收日志）
- 可能 BLE 在 Wi-Fi 同时活跃时不稳定
- 渲染 frame 与 BLE IRQ 的时序问题
- HTML 端 `writeValue` 是否被静默丢弃

### 下次继续的诊断起点
1. 让用户操作 HTML 红色预设后，观察 HTML 「设备状态」卡片显示的 `颜色 rgb(?, ?, ?)` 数字：
   - 若是 `(255, 100, 100)` → 命令到了，问题在渲染
   - 若是 `(135, 206, 235)`（默认天蓝）→ 命令没到 BLE handler
2. 改用更稳定的串口监听（Windows 上 mpremote repl + USB CDC 偶发掉线）
3. 或在 main.py 加把 `gatts_notify` 写一次确认值到 state，让 HTML 验证

## 历史决策
- **方案选型**：从 Matter / 米家自建 / HA 桥 / 纯 MQTT 中，选了**蓝牙常驻 + MQTT 公共 broker**（最快上手）
- **broker.hivemq.com**：临时测试用，**长期需要换鉴权 broker**（HiveMQ Cloud 免费版）
- **配网方式**：放弃 ImprovWiFi 协议，自建 GATT 服务（更简单，配套 HTML）
- **Wi-Fi 连接**：从阻塞改为非阻塞状态机，避免 12s 卡顿影响 BLE 渲染
