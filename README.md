# ZapNAS

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
  <img src="docs/logo.svg" width="440" alt="ZapNAS: Give your receiver a second life.">
</picture>

**Turn your Enigma2-based set-top box into a lightweight NAS.**

ZapNAS is a small web interface for managing shares, users and disks from the browser. It runs on top of the existing system on the box, needs nothing but the Python standard library, and speaks English and German.

![Overview page](docs/overview.jpg)

*Test environment with sample drives.*

## Features

- **Overview:** uptime, processor, memory, network speed and free space
- **Shares:** create, edit and remove Samba shares. Your `smb.conf` keeps its comments, order and all other settings. Every change is backed up, checked with `testparm` and rolled back if Samba rejects it.
- **Users:** Samba users and their passwords
- **Disks:** SMART data, standby and the spindown time
- **Services:** start, stop and restart Samba, NFS, MiniDLNA, WSDD, Avahi and minisatip
- **Logs:** system, Samba and ZapNAS
- **Front display:** shows IP address, free space, disk state, processor load and memory in turn
- **Home screen icon:** add the page to your phone's home screen like any other website
- **Updates:** upload a file in the browser. If the new version does not start, the previous one comes back by itself.

## Supported devices

Tested on one device: a **Vu+ Uno** with OpenPLi 8.3 (Python 3.7, Samba 4.10). Enigma2 was not running.

Other Enigma2 boxes may work, but nobody has tried yet. The front display code is written for the 12-character text display of the Uno. Without a matching display, everything else still works.

You need root access to the box, and your drives must be mounted below `/media`, which OpenPLi does by itself.

## Security

- **Use it in your home network only.** Do not make port 8080 reachable from the internet. The connection is plain HTTP, so passwords cross your network unencrypted.
- ZapNAS runs as root, because it manages services, users and disks.
- Update files carry a checksum against damage, but **no signature**. Only install files you built yourself or got from a source you trust.

## Preparing the box

This section describes OpenPLi 8.3. No custom image is needed: you install a few packages and change a few configuration files. Run the commands on the box, logged in as root over SSH.

### 1. Make room with a USB stick (if needed)

Samba's tools and Python 3 take about 45 MB. Check the free space with `df -h /usr`. If that is not enough, move `/usr` and `/var` to a USB stick that stays plugged in. The test box runs this way.

1. Plug in a stick with an **ext4** partition. `df -h` shows where it is mounted, for example `/media/usb`, and `blkid` shows its UUID.
2. Copy both folders to the stick:

   ```sh
   cp -a /usr /var /media/usb/
   ```

3. Add these three lines to `/etc/fstab`, **above** the existing line for `/var/volatile`, and insert the UUID of your stick:

   ```
   UUID=<UUID of the stick>  /media/FLASHUSB  ext4  defaults  0  0
   /media/FLASHUSB/usr       /usr             none  bind      0  0
   /media/FLASHUSB/var       /var             none  bind      0  0
   ```

4. Restart the box. `df -h` must now list the stick for `/usr` and `/var`.

The old folders stay in the internal flash, so its usage does not go down. From now on the box needs the stick to run ZapNAS.

### 2. Install packages

```sh
opkg update
opkg install samba smartmontools
```

| Function | Package | In the OpenPLi 8.3 image? |
| --- | --- | --- |
| Samba server | `samba-base` | yes |
| Samba tools for managing users, also installs Python 3 | `samba` | **no** |
| SMART data | `smartmontools` | **no** |
| Standby and spindown (`hdparm`) | `busybox` | yes |
| MiniDLNA media server (optional) | `minidlna` | **no** |
| NFS server (optional) | `nfs-utils` | yes |
| Avahi, `.local` names (optional) | `avahi-daemon` | yes |
| WSDD, shows the box in Windows Explorer (optional) | `wsdd` | yes |
| minisatip, SAT>IP server for the tuners (optional) | `minisatip` | **no** |

- **OpenPLi 10 (not tested yet):** `samba` no longer installs Python 3 there, so add the modules ZapNAS needs: `opkg install samba smartmontools python3-netserver python3-json python3-fcntl`. Do not settle for `samba-base` alone: according to the OpenPLi team, the packet signing that current Windows versions expect needs the full `samba` package.
- **Services page:** it only lists services that have their own script in `/etc/init.d`. OpenPLi starts WSDD together with Samba, so WSDD may not get a row of its own.
- **Settings:** NFS exports and MiniDLNA folders are not managed by ZapNAS. Edit `/etc/exports` and `/etc/minidlna.conf` by hand.
- **minisatip:** see [SAT>IP with minisatip](#satip-with-minisatip-optional) before you start it.

### 3. Turn off Enigma2

A NAS does not need the TV software. Turning it off frees memory and keeps it from writing to the front display as well. ZapNAS has not been tested with Enigma2 running.

OpenPLi starts Enigma2 from `/etc/inittab`. Comment out that line and restart the box:

```sh
sed -i 's|^gui:.*enigma2|#&|' /etc/inittab
reboot
```

After that there is no TV picture and no menu, so make sure SSH works first. To undo it, remove the `#` in front of `gui:` and restart.

### 4. Secure Samba

**Do not skip this step.** The configuration shipped with OpenPLi shares the entire file system of the box under the name `root`, and it treats guests as the root user.

1. Open `/etc/samba/smb-user.conf` and remove the `#` in front of `include = /etc/samba/smb-secure.conf`. This turns off guest access as root and old, insecure protocol versions.
2. After installing ZapNAS, remove the share `root` on the *Shares* page. This does not delete any files.

OpenPLi also creates a writable share for every drive it mounts by itself, unless your configuration already has a share on that drive. If you only remove such a share, it is back after the next restart. Create your own share on the drive first, then remove the automatic one.

An update of the `samba-base` package may replace `/etc/samba/smb.conf` and with it your shares. ZapNAS keeps earlier versions of the file in `/var/lib/nasgui/backups`.

## Installation

Copy the `nasgui` folder to the box. If this fails because the box has no SFTP server, use `scp -O`:

```sh
scp -r nasgui root@<IP of the box>:/tmp/
```

Then run the installer on the box:

```sh
sh /tmp/nasgui/install.sh
```

It asks for a language and a password. After that, open `http://<IP of the box>:8080`.

The program is installed to `/usr/local/nasgui`, its settings to `/etc/nasgui.json`, and backups to `/var/lib/nasgui`.

| Task | Command on the box |
| --- | --- |
| Set a new password | `python3 /usr/local/nasgui/nasgui.py --set-password`, then `/etc/init.d/nasgui restart` |
| Restart the interface | `/etc/init.d/nasgui restart` |
| Uninstall | `sh /usr/local/nasgui/install.sh --remove` |

Uninstalling keeps your shares, files and the `smb.conf` backups.

## Updating

Build an update file on your computer:

```sh
python3 tools/build_update.py
```

Then choose `dist/zapnas-<version>.update` in the browser under *System*.

## Spindown (optional)

ZapNAS does not put disks to sleep itself. It sets the time in a small script that does. If you have none yet, use the one in this repository:

1. Copy `contrib/hddsleep.sh` to `/usr/local/bin/hddsleep.sh` on the box and make it executable.
2. Set `DISK` at the top of the script to your disk, for example `sda`.
3. Start it at boot. OpenPLi runs `/etc/init.d/rcS.local` if that file exists. If you already have one, just add the second line to it. Otherwise create it with this content and make it executable with `chmod 755 /etc/init.d/rcS.local`:

   ```sh
   #!/bin/sh
   /usr/local/bin/hddsleep.sh >/dev/null 2>&1 &
   ```

The *Disks* page then shows a *Spindown* button.

## SAT>IP with minisatip (optional)

[minisatip](https://github.com/catalinii/minisatip) makes the tuners available on the network while Enigma2 is off. ZapNAS can start and stop it on the *Services* page, everything else is set up in minisatip itself. Starting and stopping was tested on the Vu+ Uno with OpenPLi 8.3, receiving TV was not.

Both programs use port 8080 by default. Move minisatip to another port **before you start it or restart the box**, otherwise ZapNAS may not come up.

- **OpenPLi 8.3:** the package has no start script, so minisatip does not appear on the *Services* page. Copy `contrib/minisatip.init` from this repository to `/etc/init.d/minisatip` on the box and make it executable with `chmod 755 /etc/init.d/minisatip`. It uses port 8081 and does not start minisatip at boot.
- **OpenPLi 10 and openATV:** the package brings its own start script. Set the port with this command (not tested yet):

  ```sh
  echo 'MINISATIP_OPTS="-x 8081"' > /etc/default/minisatip
  ```

## Development

Run the test environment on Linux and open `http://localhost:8099` (password `geheim-123`). It uses temporary files, and commands that would change the system are replaced by stubs:

```sh
python3 tests/devserver.py
```

Run all tests, which takes about a minute:

```sh
sh tests/run_all.sh
```

The tests need `testparm` (Samba), `busybox`, `curl` and a kernel that allows unprivileged user namespaces.

- The code must run on Python 3.7 and use only the standard library.
- **Texts:** the German text is the key, the English one is in `nasgui/lang.py` (backend) and `nasgui/static/i18n.js` (interface). A test reports missing and unused translations.
- **Icons:** `tools/build_icons.py` writes `nasgui/icons.py` from `docs/icon.svg`. It needs Pillow and only has to run when the icon changes.
- Paths and files use the internal name `nasgui`.

## License

[MIT](LICENSE)

ZapNAS is a private project and is not affiliated with Vu+ or OpenPLi.
