# Installation guide for the original Nikon Z7

This page takes you from nothing to a working camera. You need a computer with a
browser, and you don't need to be a programmer. Please read the page once up to
"What is not known" before you start.

> [!CAUTION]
> **You can lose the camera.** This changes the firmware, the software inside
> the camera. If the update fails or the file is wrong, the camera may never
> start again ("bricked"). No way to rescue it is known to work. The project has
> done this on one camera only, the owner's.
> Read the [risk notice](RISK_NOTICE.md) first, and only go on if you can
> accept that loss.

[What you get](#what-you-get) ·
[Before you start](#before-you-start) ·
[Part 1: make the host](#part-1-make-the-host) ·
[Part 2: install the host](#part-2-install-the-host-on-the-camera) ·
[Part 3: add the features](#part-3-add-the-features) ·
[Change or remove features](#change-or-remove-features-later) ·
[If something goes wrong](#if-something-goes-wrong) ·
[What is not known](#what-is-not-known) ·
[Build it yourself instead](#build-it-yourself-instead)

## What you get

New settings in Nikon's own menus. The [feature list](README.md#features) says
what each one does and whether it was tested on a camera. There are two parts:

- The **host** is a small loader that is added to the camera's firmware. You
  install it once, in the same way as a Nikon firmware update. It adds no
  features by itself.
- The **module** is a file on the memory card that holds the features. The host
  loads it each time the camera starts. You can change or remove it at any time,
  without another firmware update.

You will meet three files:

| File | What it is | Where it belongs |
| --- | --- | --- |
| `Z_7_0380.bin` | Nikon's own firmware update, version C 3.80 | On your computer. The host is made from it. |
| `EG161080.BIN` | The host | On the card only while you install it. |
| `Z7APP.BIN` | The module with the features | On the card, and it stays there. |

Nikon's file is not in this project, and neither is the finished host, because
most of the host file is still Nikon's software. That is why you make it
yourself, from your own copy of Nikon's update.

## Before you start

Check your camera. All three must be true:

1. It is the original Z7. Not the Z7 II, not the Z6 or any other model.
2. **MENU > Setup menu > Firmware version** shows **C 3.80**. If the number
   after C is lower, first do a normal update with the file and the steps on
   [Nikon's Z7 page](https://downloadcenter.nikonimglib.com/en/download/fw/558.html),
   then come back.
3. It does not have Nikon's RAW video output upgrade. That is a paid service by
   Nikon for recording RAW video on an external recorder. To check, open
   **MENU > Setup menu > HDMI > Advanced**. If there is an item **RAW output
   options**, the camera has the upgrade. Then stop, this host is not for it.

You also need:

- a computer with a browser and an internet connection,
- a memory card that fits the camera, and a card reader,
- a fully charged battery.

## Part 1: make the host

### Step 1: download Nikon's firmware

Open [Nikon's Z7 page](https://downloadcenter.nikonimglib.com/en/download/fw/558.html),
go to the end of the page, select **Accept** and click **Download**. Use a
computer: Nikon doesn't offer the download on a phone.

You should see: a file `Z_7_0380.bin` in your Downloads folder, about 33 MB
(34,472,614 bytes). There is nothing to unpack. Nikon says that a camera with
3.80 doesn't need this update. That's right, but you need the file itself to make
the host.

### Step 2: make the host in your browser

Open the page
[Camera host for the Nikon Z 7](https://mitsugoshi.github.io/nikon-z-custom-builder/z7-host.html)
and choose your `Z_7_0380.bin` there.

The page checks Nikon's file, adds the loader and checks the result. All of this
happens in your browser. Nothing has to be installed and nothing is uploaded.

To check a file, the page compares its checksum. That is a fingerprint of a file:
if one byte is different, the checksum is completely different. You only get the
host if it is exactly the file that was installed on the owner's Z7 on
November 22, 2026.

You should see: a message that your host is ready. If you see an error instead,
you get no file. Download Nikon's file again and choose the new one.

### Step 3: save the host

Read the warning on the page, confirm it and save the file.

You should see: a file `EG161080.BIN` (33,058,842 bytes) in your Downloads folder.
If it is called `EG161080 (1).BIN`, an older one is still there. Delete both and
save it again, because the camera looks for the exact name.

You don't want to use the page? You can also
[build the host yourself](#build-it-yourself-instead) with commands on your PC.
The result is the same file.

## Part 2: install the host on the camera

### Step 4: look at the camera once more

Charge the battery fully. Take the memory card out and switch the camera on. It
should start as always, and **MENU > Setup menu > Firmware version** should show
C 3.80. If not, stop here.

### Step 5: empty the card

Copy your photos to the computer first, because this deletes everything on the
card. Then put the card into the camera and choose **MENU > Setup menu > Format
memory card**.

This also removes a `Z7APP.BIN` that may still be on the card. It must not be
there: a loaded module keeps running while the camera writes the update. If it
hangs, the update is cut off halfway.

Then switch the camera off and take the card out. Switching off matters: a module
that was loaded at the start keeps running until then, even if it is no longer on
the card.

### Step 6: copy the host to the card

Put the card into the card reader. Copy `EG161080.BIN` to the top level of the
card, not into a folder. It must be the only `.BIN` file on the card.

Check the copy. On Windows, open the Start menu, type `PowerShell` and press
Enter. That is a window for typing commands. Paste this line, replace `E:` with
the letter of your card, and press Enter:

```powershell
(Get-FileHash E:\EG161080.BIN -Algorithm SHA256).Hash -eq 'f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140'
```

You should see: `True`. If it says `False`, the copy is damaged: do steps 5 and
6 again, or take another card. If it says `Cannot find drive` or `Cannot find
path`, the letter is wrong or the file is not on the top level of the card. Look
up the letter in File Explorer and try again.

On a Mac, open Terminal, type `shasum -a 256` and a space, drag `EG161080.BIN`
from the card into the window and press Enter. On Linux, do the same with
`sha256sum`. The line must start with
`f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140`. If it doesn't,
don't use this card.

Then eject the card (on Windows, right-click it in File Explorer and choose
**Eject**) and take it out.

### Step 7: start the update

From the moment you choose Yes until the camera says that it is finished: do not
switch it off, do not press any buttons, and do not remove the battery, the card
or the lens.

1. Put the card into the camera and switch it on.
2. Open **MENU > Setup menu > Firmware version**.
3. Highlight **Update** and press OK.
4. The camera asks if you want to update. Choose **Yes**.

Don't be surprised if the camera shows 3.80 as both the current and the new
version. The host keeps Nikon's version number.

If **Update** is missing or the camera shows an error, stop. Don't try to get
around it.

You should see: a message that the update is finished. Its exact words are not
in the project's notes.

### Step 8: remove the host file from the card

Follow the message on the camera, then switch it off and take the card out. On
the computer, delete `EG161080.BIN` from the card.

### Step 9: first start without a card

Switch the camera on with no card in it. Check that the live picture appears,
that MENU and the touch screen work, and that it switches off normally.

You should see: a camera that works as before. **Firmware version** still says
C 3.80, and there are no new settings yet. They come with the module.

If something is odd, stop here. Don't add the module, and don't run the update
again to see if that helps.

## Part 3: add the features

### Step 10: choose your features

Open the
[builder page for the Z7](https://mitsugoshi.github.io/nikon-z-custom-builder/#z7-tylermcm=).
Switch off what you don't want, press **Build** and save the file. Nothing has to
be installed for this.

Leave **Photo highlights (zebra stripes)** off, as it is at the start. With it,
the whole module does not start on your host. All other features on the page are
made for this host. Many of them have only been checked on a computer so far; the
page shows this for each one.

You should see: a file `Z7APP.BIN`. If your computer calls it `Z7APP (1).BIN`, an
older one is still in the folder. Delete both and save it again.

### Step 11: copy the module to the card

Copy `Z7APP.BIN` to the top level of the card, next to the folder `DCIM` if there
is one. Then eject the card.

### Step 12: start the camera with the card

Put the card in and switch the camera on. Don't run **Update** this time. The
module is not a firmware update.

You should see: new rows in Nikon's menus. In **MENU > Custom Settings** look for
d9 Starlight view and a14 Trap focus, which are in every module from the page.
Nearly all new settings start switched off.

That's it. Your camera is ready.

## Change or remove features later

For this you leave the host alone. Only `Z7APP.BIN` changes.

- **Other features:** make a new `Z7APP.BIN` on the builder page. Switch the
  camera off and replace the old file on the card.
- **No features:** delete `Z7APP.BIN`, or use a card without it. The camera then
  works like a normal Z7. The host stays in the camera, but has nothing to load.
- **Several cards:** each card needs its own copy.
- **Formatting a card deletes the module.** Keep a copy of `Z7APP.BIN` on your
  computer.
- **Before every firmware update,** also one from Nikon: switch the camera off,
  take `Z7APP.BIN` off the card, and only then switch it on for the update.
- **Host and module are made only for C 3.80.** If Nikon ever brings out a newer
  version and you install it, don't expect the features to work, and leave
  `Z7APP.BIN` off the card.

## If something goes wrong

### On the computer

| You see | What to do |
| --- | --- |
| The host page does not accept your file | It is not Nikon's original `Z_7_0380.bin`, or the download is not complete. Do step 1 again. |
| The host page accepts the file, but says that the result is not the expected one | You get no file. Please [report it](https://github.com/Mitsugoshi/nikon-z-custom-builder/issues) with the line that the page shows. |
| `False` in step 6 | Don't use this card in the camera. Do steps 5 and 6 again, or take another card. |
| An error message after a command | See [Error messages of the commands](#error-messages-of-the-commands). |

### On the camera

| What happens | What to do |
| --- | --- |
| **Update** is missing, or an error appears before the update starts | Stop. Check that the file is called exactly `EG161080.BIN`, that it is on the top level of the card, that no other `.BIN` file is there, and that the check in step 6 says `True`. If all of this is right, don't force it. Ask in [Discussions](https://github.com/tylermcm/nikon-z7-extensions/discussions). |
| The update fails, or the camera does not start afterwards without a card | There is no known way to repair this at home. Nikon's guide says to take a camera that no longer works after an update to a Nikon service centre. Whether they help when the firmware was modified is not known. |
| The camera starts without the card, but freezes with it | Make sure that no firmware update is running. Switch the camera off; if it does not react, take the battery out. Take the card out and start without it. This helped on the owner's camera, but it is no promise. Delete `Z7APP.BIN` from the card and [report it](https://github.com/tylermcm/nikon-z7-extensions/issues) with the features you had chosen. |
| The camera works, but the new settings are missing | Check that the file is called exactly `Z7APP.BIN` and is on the top level of the card. Make sure that Photo highlights (zebra stripes) was off when you made it. |

## What is not known

- **Going back to Nikon's firmware.** Taking the card out or deleting the module
  does not remove the host. If the camera still starts and its firmware menu
  works, installing `Z_7_0380.bin` in the same way might bring Nikon's firmware
  back. According to the notes this was never tested. Nikon's page only names
  versions 1.00 to 3.70 as a starting point for this update.
- **Rescuing a camera that does not start.** The notes know of no button, cable
  or device that was shown to work.
- **Other cameras.** The host was installed on one Z7. That it works there does
  not prove that it is safe on yours.
- **The commands below on every PC.** They come from the project's own scripts
  and were checked on Linux, but not yet step by step on a Windows PC. If one
  behaves differently, please [tell us](https://github.com/tylermcm/nikon-z7-extensions/issues).

The details are in the notes on
[the installed host](notes/WORKER_GUARD_HOST_ASSESSMENT.md),
[the first tests after the update](notes/WORKER_POST_UPDATE_CONTROLS.md) and
[the camera's update menu](notes/FLASH_ASSESSMENT.md). Nikon's own
[update guide](https://download.nikonimglib.com/archive3/jFBMN00KI4Ix03x9LuU85FxJko41/Z-series_FirmUp_Win_En.pdf)
(PDF) shows the camera screens.

## Build it yourself instead

These steps make the same host with commands on your own PC, without the
[host page](https://mitsugoshi.github.io/nikon-z-custom-builder/z7-host.html).
They replace steps 2 and 3. You need a 64-bit Windows PC (x64) with an internet
connection; for Linux see [below](#linux).

You will copy a few commands into a window. Copy each grey box as it is, paste
it, press Enter, and wait until you can type again. If something else happens
than what is described here, look at
[Error messages of the commands](#error-messages-of-the-commands).

### Step B1: install Python

The tools of this project are written in the language Python. Open
[python.org](https://www.python.org/downloads/windows/). At the top, under
**Python install manager**, click **Installer (MSIX)**, open the file and install
it. If you already have Python 3.12 or newer (64-bit), you can skip this step.

### Step B2: download this project

On the [project page](https://github.com/tylermcm/nikon-z7-extensions) click
**Code**, then **Download ZIP**. Right-click the ZIP and choose **Extract All**.
Pick a short folder without spaces in its name, for example `C:\z7`.

If you use Git, this does the same:

```powershell
git clone https://github.com/tylermcm/nikon-z7-extensions.git
```

You should see: a folder that contains `INSTALL.md`, `README.md` and
`Setup-Z7.ps1`. From the ZIP it is called `nikon-z7-extensions-main`. This is
the project folder.

### Step B3: open PowerShell in the project folder

PowerShell is the window for typing commands. It is part of Windows. Open the
project folder in File Explorer, click into the address bar at the top, type
`powershell` and press Enter. Then check that you are in the right place:

```powershell
Test-Path .\Setup-Z7.ps1
```

You should see: `True`. If it says `False`, the window is in another folder.

Use this window for all commands below. If you close it, open it again in the
same way.

### Step B4: give the project its own Python

```powershell
py -3 -m venv .venv
```

You should see: a new folder `.venv` in the project folder. The first time,
Windows may download Python itself before that and show a few lines about it. The
commands below start with `.venv\Scripts\python.exe` because of it. Plain
`python` would not find the extra parts from the next step.

### Step B5: install the extra parts

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-lab.txt
```

You should see: several downloads, then a line that starts with
`Successfully installed`. You can ignore a notice about a new version of pip.

### Step B6: check Nikon's file

Do [step 1](#step-1-download-nikons-firmware) if you don't have the file yet. This
command compares the checksum of your download with the right one:

```powershell
(Get-FileHash "$env:USERPROFILE\Downloads\Z_7_0380.bin" -Algorithm SHA256).Hash -eq '07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2'
```

You should see: `True`. If it says `False`, stop. The file is damaged or is a
different one. Download it again.

### Step B7: put Nikon's file into the folder .private

Make the folder:

```powershell
New-Item -ItemType Directory -Force .private\stock
```

Copy the file into it:

```powershell
Copy-Item "$env:USERPROFILE\Downloads\Z_7_0380.bin" .private\stock
```

You should see: the file `Z_7_0380.bin` in the folder `.private\stock`.

What is `.private`? It is a folder on your own PC for Nikon's file and for
everything that is made from it. You won't find it on GitHub, because the
commands on this page create it. Git, the program that uploads changes to this
project, is told to skip it (in the file `.gitignore`). Please don't share what
is in it.

### Step B8: install the compiler

A compiler turns the project's source code into code that the camera can run.
This project uses one called Zig, version 0.15.2.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Setup-Z7ModuleToolchain.ps1
```

Windows normally blocks scripts from the internet. `-ExecutionPolicy Bypass`
allows this one script, this one time. It does not change your Windows settings.
The script downloads about 93 MB from ziglang.org, checks the checksum and
unpacks the compiler into `.private\toolchain`.

You should see: a short list with `"version"` and `"0.15.2"` in it.

### Step B9: make the host

```powershell
.venv\Scripts\python.exe tools/build_z7_module_host.py --display-hooks --output .private/builds/HOST
```

You should see: one long line that starts with `{"main_bytes": 33058840` and
contains `"reproducible": true` and `"eg_crc_zero": true`.

The line ends with `"emulator_only": true`, and the new file is called
`module-host.emulator.eg.bin`. Both are old names, from the time when the host
had only run in an emulator, a program that imitates the camera on a PC.

Use exactly this command. The tool has more options, and one of them
(`--serial-zebra-hooks`) makes a newer host for zebra stripes. Don't install
that one: its own
[review notes](notes/ISSUE15_EXCLUSIVE_FREE_REVIEW.md) still say "do not flash",
and the stripes do not appear yet.

### Step B10: check the host

```powershell
(Get-FileHash .private\builds\HOST\module-host.emulator.eg.bin -Algorithm SHA256).Hash -eq 'f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140'
```

You should see: `True`. Then your file (33,058,842 bytes) is exactly the one
that was installed on the owner's Z7 on November 22, 2026.

**If it says `False`, stop. Do not put this file on a camera,** even if
everything before looked right.

### Step B11: give the host its real name

The camera looks for the name `EG161080.BIN`. Make a copy with this name:

```powershell
Copy-Item .private\builds\HOST\module-host.emulator.eg.bin .private\builds\HOST\EG161080.BIN
```

Open the folder:

```powershell
Invoke-Item .private\builds\HOST
```

You should see: a window with the file `EG161080.BIN` in it. Keep it open.

Now go on with [Part 2](#part-2-install-the-host-on-the-camera).

### Error messages of the commands

These messages come from the project's tools and from Windows. Around them there
may be many more lines. Look for the words shown here; the last lines are usually
the important ones.

| You see | What to do |
| --- | --- |
| `running scripts is disabled on this system` or `is not digitally signed` | Windows blocks the script. Start it with the full command from this page, which begins with `powershell -NoProfile -ExecutionPolicy Bypass -File`. `Start-Z7.cmd` does the same by itself. |
| `The term 'py' is not recognized` | Python is missing (step B1), or the window was open before you installed it. Close the window and do step B3 again. If that doesn't help, try `python -m venv .venv` in step B4. |
| `No matching distribution found for numpy` | Your Python is older than 3.12. Install a newer one, delete the folder `.venv` and go on from step B4. |
| `The module '.venv' could not be loaded` | The window is in the wrong folder (step B3), or step B4 is missing. |
| `Cannot find path`, with `Z_7_0380.bin` | The download is in another folder or has another name, for example `Z_7_0380 (1).bin`. Move it to Downloads and give it its right name. |
| `False` in step B6 or B10 | Stop. Don't use this file. Start again from the step where it was made or copied. |
| `FileNotFoundError`, with `Z_7_0380.bin` in the last line | Nikon's file is not in `.private\stock`. Do step B7. |
| `FileNotFoundError`, without `Z_7_0380.bin`, for example `The system cannot find the file specified` | The compiler is missing. Do step B8. |
| `Requires exact original Z7 C 3.80 container` | The file in `.private\stock` is not Nikon's original. Delete it, download Nikon's file again (step 1) and go on from step B6. |
| `Choose a new output directory under .private` | The folder `HOST` is already there, from an earlier try. Use a new name such as `.private/builds/HOST2`, and the same name in steps B10 and B11. |
| `Review output already exists` | The same, when you build a module yourself. Use a new name instead of `NEW`. |
| `No module named 'keystone'` or `Sound feature requires keystone-engine` | You used plain `python`, or step B5 is missing. Start the command with `.venv\Scripts\python.exe`. |
| `can't open file`, with `build_z7_module_host.py` | The window is in the wrong folder. Do step B3 again. |
| `A prior partial download exists` or `Downloaded Zig archive checksum mismatch` | The download in step B8 was cut off. Delete the file that ends with `.part` in `.private\downloads` and do step B8 again. |
| `Incomplete private Zig extraction` | Unpacking in step B8 was cut off. Delete the folder `zig-x86_64-windows-0.15.2` in `.private\toolchain` and do step B8 again. |
| `Security Warning: Script Execution Risk` | [Newer versions of Windows](https://support.microsoft.com/help/5074596) may ask this before a download. The project's scripts only save the file and then check its checksum. Type `Y` and press Enter. Enter alone cancels the download; then run the command again. |

## Optional: the emulator and Setup-Z7.ps1

You don't need this for the camera. The emulator is for people who want to
develop features.

`Setup-Z7.ps1` does steps B4 to B7 by itself and then builds the emulator. For
that it downloads MSYS2 (a large set of build tools) and the source code of QEMU
(the program the emulator is based on). It needs several GB of disk space, a project
folder without spaces in its path, and
[Developer Mode](https://learn.microsoft.com/en-us/windows/advanced-settings/developer-mode)
in Windows. Compiling QEMU is a lot of work for the PC; the notes don't say how
long it takes. The script expects Nikon's file in Downloads:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup-Z7.ps1
```

- It does not install the compiler of step B8.
- It also makes firmware files for the emulator, in other folders under
  `.private\builds`. Never put those on a camera. Only the file that passes the
  check in step B10 is the host.
- If it stopped with an error while building the emulator, the host is not
  affected. Steps B4 to B7 come first and are probably done. To find out, run the
  two commands below. If they say `ready` and `True`, go on with step B8.

```powershell
.venv\Scripts\python.exe -c "import keystone, capstone, unicorn; print('ready')"
```

```powershell
Test-Path .private\stock\Z_7_0380.bin
```

More: [WINDOWS_BUILD.md](notes/WINDOWS_BUILD.md).

## Optional: build a module yourself

The builder page is the easy way. To compile a module on your PC, do steps B1
to B5 and B8, then for example:

```powershell
.venv\Scripts\python.exe tools/build_z7_lcd_volatile.py --comp-ref-d18 --output .private/builds/NEW
```

You should see: one line with `"reproducible": true`. The module is
`.private\builds\NEW\Z7APP.BIN`. The option `--comp-ref-d18` stands for one fixed
set of features; the notes of each feature name theirs. The next command checks
the file with the same rules as the host in the camera and ends with `passed`:

```powershell
.venv\Scripts\python.exe tools/check_z7_module_budget.py .private/builds/NEW
```

Read the feature's notes before you use a module, and keep the previous
`Z7APP.BIN` so that you can go back to it. `tools/prepare_z7_card_bundle.py`
makes a card folder with a checklist, but it only accepts a module whose checksum
is the one in the feature's notes. The source code has changed since those were
written, so at the moment it stops with `refusing to bundle`.

## Linux

The same steps with Python 3.12 or newer, in a terminal in the project folder.
Put Nikon's `Z_7_0380.bin` into `.private/stock` after the third command.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lab.txt
mkdir -p .private/stock .private/toolchain
curl -L -o .private/toolchain/zig.tar.xz https://ziglang.org/download/0.15.2/zig-x86_64-linux-0.15.2.tar.xz &&
echo "02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239  .private/toolchain/zig.tar.xz" | sha256sum -c &&
tar -xJf .private/toolchain/zig.tar.xz -C .private/toolchain
```

Check Nikon's file, make the host and check it. Both checks must say `OK`. If one
says `FAILED`, the commands stop and no `EG161080.BIN` is made. Don't use any file
from that try.

```sh
echo "07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2  .private/stock/Z_7_0380.bin" | sha256sum -c &&
.venv/bin/python tools/build_z7_module_host.py --display-hooks --output .private/builds/HOST &&
echo "f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140  .private/builds/HOST/module-host.emulator.eg.bin" | sha256sum -c &&
cp .private/builds/HOST/module-host.emulator.eg.bin .private/builds/HOST/EG161080.BIN
```

Then go on with [Part 2](#part-2-install-the-host-on-the-camera).
