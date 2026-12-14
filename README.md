<p align="center">
  <img src="screenshots/lowkey-banner.png" width="100%" alt="Lowkey – AirPods Pro 2 battery monitor for Windows">
</p>

<p align="center">
  <strong>AirPods Pro 2 battery monitor for Windows</strong><br>
  See estimated listening time and get battery alerts.
</p>

<p align="center">
  <a href="https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest/download/Lowkey.exe"><img src="screenshots/download.svg" width="384" alt="Download Lowkey.exe for Windows x64"></a>
</p>

<p align="center">
  <a href="https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest"><img src="https://img.shields.io/github/v/release/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows?label=Release&amp;logo=github&amp;logoColor=white&amp;labelColor=263632&amp;color=087453" alt="Latest GitHub release"></a> <a href="https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest"><img src="https://img.shields.io/github/downloads/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/latest/Lowkey.exe?label=Downloads&amp;labelColor=263632&amp;color=087453" alt="EXE downloads for the latest release"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Windows-x64-2266A4?labelColor=263632" alt="Windows x64"></a> <a href="#how-the-estimate-works"><img src="https://img.shields.io/badge/Bluetooth-LE-2266A4?logo=bluetooth&amp;logoColor=white&amp;labelColor=263632" alt="Bluetooth Low Energy"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &nbsp;·&nbsp;
  <a href="https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest">Release notes</a> &nbsp;·&nbsp;
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<p align="center">
  <img src="screenshots/listening.png" width="368" alt="Light mode showing three hours left, with the left earbud at 60% and the right at 70%">
  <img src="screenshots/low-battery.png" width="368" alt="Dark mode with an orange dial at the 30-minute alert threshold">
</p>

<p align="center"><sub>Sample readings in light and dark mode.</sub></p>

## Quick start

**No Python or administrator access required.** You'll need AirPods Pro 2 and a 64-bit Windows PC with Bluetooth Low Energy. Lowkey follows your Windows theme. Tested on Windows 11 x64.

1. [Download **Lowkey.exe**](https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest/download/Lowkey.exe) and save it somewhere permanent. The GitHub source archives are for developers.
2. Double-click **Lowkey.exe**. The first launch may take a few seconds. This release is unsigned, so Windows may show a publisher warning. The [release notes](https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest) include the SHA-256 checksum.
3. Open your AirPods case near the PC and connect the earbuds to Windows. Their Bluetooth name must contain `AirPods Pro`.
4. Lowkey updates automatically, even in the system tray. If the first reading takes a while, briefly open the case again near your PC.

Close the window to keep monitoring in the system tray. Click the number or headphone icon to reopen Lowkey. You can also right-click it and choose **Open** or **Quit**. If the icon is behind the arrow, drag it next to the clock.

**Updating** · Quit Lowkey from the tray, then replace the old EXE with the new one. Your preferences stay on this PC. If you used PodMinutes, quit it and remove its old startup shortcut before switching.

## Tray percentage and alerts

**Tray percentage** shows the lower charge of the active earbuds by default. If Windows only provides a combined percentage, Lowkey uses that instead. You can also select the left earbud, right earbud or charging case. A headphone icon means the selected reading is unavailable.

Hover over the icon for the available levels and listening time. A plus sign marks a charging device. A dash means the reading is missing.

**Alert me at** lets you check several times in one menu. Choose any combination of 60, 45, 30, 20, 15, 10 and 5 minutes. The default is 30 minutes. Clear all checks to turn off low-battery alerts. Changes are saved immediately.

<img src="screenshots/alerts-menu.png" width="224" alt="Alert menu with 30, 15 and 5 minutes selected">

Alerts follow estimated earbud time, even if you display the case percentage. If one reading crosses several selected times, Lowkey shows a single alert.

<img src="screenshots/alert.png" width="406" alt="AirPods battery low alert showing about 30 minutes of listening time left">

The alert appears at the bottom right of your primary screen without taking keyboard focus. It closes after **10 seconds** or when you click **OK**. It does not go into Windows notification history.

## How the estimate works

Lowkey listens for Bluetooth broadcasts, including the brief packets sent when you open the case. When the battery level, charging state or active earbud changes, Lowkey checks the connection and updates the display. Changes usually appear within a few seconds of receiving a packet. The time beside the data source shows when the reading was taken.

Lowkey checks the connection about every 30 seconds and when you reopen the window. If fresh readings are missing, it runs an active scan when you connect and every 10 minutes after that. Windows can also supply a single battery level.

- **Bluetooth** reports the earbuds in 10% steps. The active earbud with the lower charge determines the estimate. The case battery never counts toward listening time.
- **Windows** means Windows supplied a combined reading. Individual levels may be unavailable.
- **Projected listening time** uses the last real measurement from the same connection. The percentage is the last measured value. The estimate counts down during playback pauses too.

Lowkey assumes five hours on a full charge, so 60% means roughly three hours. Calls, volume and battery age can change the actual runtime. A disconnect, device switch or extended sleep clears the estimate. **Without a real reading, there is no countdown or low-battery alert.**

## Troubleshooting

| What you see | What to try |
| --- | --- |
| **Waiting for AirPods** | Check the device name and make sure Windows shows the AirPods as connected. |
| **No battery data** | With Lowkey running, open the case near your PC. Some adapters receive audio but no usable battery packets. |
| **Multiple signals** | Move other AirPods away from the PC. Similar nearby pairs cannot always be distinguished. |
| **No reading** under Case | Open the case near the PC. Missing case data does not prevent an earbud estimate. |
| No EXE in the ZIP | Get **Lowkey.exe** from the [release assets](https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest). |

## Start with Windows (optional)

Press **Win + R**, type `shell:startup` and press Enter. Right-click in the folder, choose **New → Shortcut** and use the path to your copy of Lowkey.exe followed by `--tray`. Replace the folder in this example with your own.

```text
"C:\Apps\Lowkey\Lowkey.exe" --tray
```

The shortcut starts Lowkey in the tray at sign-in. Remove the shortcut to disable automatic startup.

## Privacy

Battery readings and device addresses stay in memory. The EXE stores your two preferences in `%LOCALAPPDATA%\Lowkey\settings.ini`. Lowkey does not upload readings, change pairing or install Bluetooth drivers.

## Run from source or build the EXE

Only developers need [Python 3.12 for Windows x64](https://www.python.org/downloads/release/python-31210/) with the Python launcher. Extract the [source ZIP](https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/archive/refs/heads/main.zip) and double-click **Start.cmd**. It installs dependencies in `.venv` on first launch. The source version keeps `settings.ini` beside the script.

To run the tests and create `dist\Lowkey.exe`, open PowerShell in the source folder. The tests simulate Windows devices and radio packets.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --noupx --name Lowkey --icon Lowkey.ico --version-file version.txt lowkey.py
```

## Credits and dependencies

The Windows build includes Python, Bleak, PyWinRT and Qt for Python. See [third-party notices](https://github.com/Leonardoxfrr/Lowkey-AirPods-Battery-Monitor-for-Windows/releases/latest/download/THIRD-PARTY-NOTICES.txt) for licenses and source links. To use a modified Qt library, install your compatible PySide6 and Shiboken6 builds into the build environment and rerun the PyInstaller command.

The decoder draws on the [AirPods BLE message format](https://github.com/f-fritz/ha-airpods-bridge#how-the-decoding-works) and [PodDeck field notes](https://mrtz.app/work/poddeck/). Lowkey is an independent project and is not affiliated with Apple.
