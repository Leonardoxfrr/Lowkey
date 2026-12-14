# PodMinutes

**How much listening time do your AirPods have left?** PodMinutes reads your AirPods Pro 2 battery on Windows, estimates the time left and warns you when you have about 30 minutes remaining.

**[Download the ZIP](https://github.com/Leonardoxfrr/PodMinutes/archive/refs/heads/main.zip)** · [Quick start](#quick-start) · [Troubleshooting](#troubleshooting)

<p align="center">
  <img src="screenshots/listening.png" width="47%" alt="Light mode showing three hours left, with the left earbud at 60% and the right at 70%">
  <img src="screenshots/low-battery.png" width="47%" alt="Dark mode with an orange dial at the 30-minute alert threshold">
</p>

The screenshots show the actual Windows app with sample readings. PodMinutes follows your Windows light or dark theme.

## Quick start

You'll need a Windows PC with Bluetooth Low Energy, AirPods Pro 2 and [Python 3.12 for Windows](https://www.python.org/downloads/release/python-31210/) with the Python launcher. Tested on Windows 11 with 64-bit Python 3.12.

1. Download the ZIP above and choose **Extract All**. Keep the extracted folder somewhere permanent.
2. Double-click **Start.cmd**. The first launch needs internet access to install the Python packages in a local `.venv` folder.
3. Open your AirPods case near the PC and connect the earbuds to Windows. Their Bluetooth name must contain `AirPods Pro`.
4. Select **Check now** or press **F5**. If the first reading takes a while, leave PodMinutes open and briefly open the case again.

Close the window to keep monitoring in the system tray. Click the headphone icon to reopen it. Right-click the icon and select **Quit** to stop monitoring.

## Set up your alert

| Setting | What to choose |
| --- | --- |
| **Alert me at** | How much listening time you want left when the alert appears. The default is 30 minutes. |
| **Full charge lasts** | How long your earbuds usually last on a full charge. The default is 5 hours. |
| **Test alert** | Preview the pop-up without changing your battery reading or alert threshold. |

<img src="screenshots/alert.png" width="406" alt="AirPods battery low alert showing about 30 minutes of listening time left">

The alert appears at the bottom right of your primary screen without taking keyboard focus. It closes after **10 seconds** or when you click **OK**. It does not go into Windows notification history.

## How the estimate works

PodMinutes listens for Bluetooth broadcasts, including the brief packets sent when you open the case. It checks the connection about every 30 seconds. When fresh data is missing, it runs an active scan on connection and every 10 minutes. Windows can also supply a single battery level.

- **Bluetooth** reports the earbuds in 10% steps. The active earbud with the lower charge determines the estimate. The case battery never counts toward listening time.
- **Windows** means Windows supplied a combined reading. Individual levels may be unavailable.
- **Projected listening time** uses the last real measurement from the same connection. The percentage is the last measured value. The estimate counts down during playback pauses too.

With the default five-hour setting, 60% means roughly three hours. Calls, volume and battery age can change the actual runtime. A disconnect, device switch or extended sleep clears the estimate. **Without a real reading, there is no countdown or low-battery alert.**

## Troubleshooting

| What you see | What to try |
| --- | --- |
| **Waiting for AirPods** | Check the device name and make sure Windows shows the AirPods as connected. |
| **No battery data** | Start PodMinutes before opening the case, move the case closer and press **F5**. Some adapters receive audio but no usable battery packets. |
| **Multiple signals** | Move other AirPods away from the PC. Similar nearby pairs cannot always be distinguished. |
| **No reading** under Case | Open the case near the PC. Missing case data does not prevent an earbud estimate. |
| The launcher closes or setup fails | Run `py -3.12 --version` in a terminal. If it fails, install Python 3.12 with the launcher. Then run **Start.cmd** again. |

## Start with Windows (optional)

Run **Start.cmd** once first. Then press **Win + R**, type `shell:startup` and press Enter. Create a shortcut in that folder with this target, replacing both example paths with your extracted folder.

```text
"C:\Apps\PodMinutes\.venv\Scripts\pythonw.exe" "C:\Apps\PodMinutes\podminutes.py" --tray
```

The shortcut starts PodMinutes in the tray at sign-in. Remove the shortcut to disable automatic startup.

## Privacy and development

Battery readings and device addresses stay in memory. PodMinutes saves your two preferences in `settings.ini` beside the script. It does not upload readings, change pairing or install Bluetooth drivers.

To run the tests after setup, open PowerShell in the extracted folder. The tests simulate Windows devices and radio packets, so you can leave your AirPods disconnected.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

The decoder draws on the [AirPods BLE message format](https://github.com/f-fritz/ha-airpods-bridge#how-the-decoding-works) and [PodDeck field notes](https://mrtz.app/work/poddeck/). PodMinutes is an independent project and is not affiliated with Apple.
