# windivert_redirect.py

[Bahasa Indonesia](README.md) | **English**

A Python **1-to-1 IPv4 destination NAT (DNAT)** tool that redirects all traffic
destined for `--from-ip` to `--to-ip`, then restores the reply source address
so the sending application still sees replies from `--from-ip`.

It runs on **Windows**, **WSL 2**, and **native Linux**. There is no dedicated
installer: the program is a portable script, and the only things you install
are the platform dependencies (Python, pydivert on Windows, or iptables on
Linux/WSL).

| Platform | Backend | Status | Privileges |
|---|---|---|---|
| Windows 10/11 64-bit | pydivert / WinDivert | Supported | Administrator |
| WSL 2 (tested on Ubuntu 20.04+) | iptables + conntrack | Tested end-to-end | `sudo` / root |
| Native Linux (modern distro) | iptables + conntrack | Supported — same backend as WSL | `sudo` / root |

**Not supported:** WSL 1, macOS, and IPv6.

> Runtime log/error messages are currently printed in Indonesian; the commands,
> behavior, and documentation here are in English.

**Use this only on systems/networks you own or are authorized to test.**

> WinDivert is a Windows kernel driver and **cannot** run inside WSL.
> Therefore:
>
> - on **Windows**, the program uses pydivert/WinDivert;
> - on **WSL and native Linux**, the program uses Linux netfilter
>   (iptables + conntrack).
>
> The end result is the same. In WSL, the rules live only inside WSL and do not
> affect Windows applications.

---

## Folder structure

```text
windivert_redirect/
├── windivert_redirect.py   # main program (Windows + WSL/Linux)
├── README.md               # Indonesian documentation
├── README.en.md            # this English documentation
├── requirements.txt        # Windows dependency (pydivert)
├── run_windows.bat         # Windows launcher (requires Administrator)
└── run_linux.sh            # WSL/Linux launcher (automatic sudo)
```

All commands below assume you are **inside the `windivert_redirect/` folder**,
unless the command is explicitly run from Windows PowerShell or from another
machine.

---

## 1. Download / getting the program

This project is **not installed from a package manager** and has no installer.
"Downloading" here means copying the `windivert_redirect/` folder (or its ZIP
archive) to the machine where you want to run it.

### 1.1 From WSL to Windows

The easiest way: from inside the project folder, run:

```bash
explorer.exe .
```

That opens the project folder in Windows Explorer. Copy the folder to your
Desktop or another location in Windows.

Alternatively, copy it from the terminal — run this from the project's parent
folder:

```bash
cp -r windivert_redirect /mnt/c/Users/<USER-WINDOWS>/Desktop/
```

Replace `<USER-WINDOWS>` with your Windows username. If you forget it:

```bash
cmd.exe /c echo %USERPROFILE%
```

### 1.2 Creating a ZIP (optional, makes transfer easier)

From the project's parent folder. If you are inside `windivert_redirect/`,
run `cd ..` first, then:

```bash
zip -r windivert_redirect.zip windivert_redirect \
    -x 'windivert_redirect/__pycache__/*' 'windivert_redirect/*.pyc'
```

The ZIP will be created next to the project folder. If `zip` is not installed:

```bash
sudo apt update && sudo apt install -y zip
```

If a ZIP is shipped with the project, it sits in the same parent folder as
`windivert_redirect/`.

### 1.3 Sending it to another Linux machine

The easiest way: create the ZIP, then send it with `scp`:

```bash
scp windivert_redirect.zip user@<IP-LINUX>:~/
```

Then on the target Linux machine:

```bash
unzip windivert_redirect.zip
cd windivert_redirect
chmod +x run_linux.sh
```

You can also send the folder directly:

```bash
scp -r windivert_redirect user@<IP-LINUX>:~/
```

or use `rsync`:

```bash
rsync -av windivert_redirect/ user@<IP-LINUX>:~/windivert_redirect/
```

### 1.4 If you received a ZIP

**Windows:**

1. Right-click `windivert_redirect.zip`.
2. Choose **Extract All...**.
3. Open the extracted folder.

**Linux/WSL:**

```bash
unzip windivert_redirect.zip
cd windivert_redirect
chmod +x run_linux.sh
```

If `unzip` is not installed:

```bash
sudo apt update && sudo apt install -y unzip   # Debian/Ubuntu
```

### 1.5 If the project is shared as a Git repository

```bash
git clone <REPOSITORY-URL>
cd windivert_redirect
```

Replace `<REPOSITORY-URL>` with the repository URL you were given. If you only
received a folder/ZIP, you do not need this step.

---

## 2. Installing dependencies

### 2.1 Windows 10/11

**Requirements:**

- Windows 10/11 **64-bit**.
- **64-bit** Python 3.8 or newer (3.10+ recommended).
- **Administrator** privileges.
- The `pydivert` package (it bundles `WinDivert.dll` and the
  `WinDivert64.sys` driver).

**Steps:**

1. Open PowerShell or CMD **as Administrator**.

2. Enter the project folder:

   ```powershell
   cd C:\path\to\windivert_redirect
   ```

3. Check Python:

   ```powershell
   python --version
   python -c "import struct; print(struct.calcsize('P') * 8, 'bit')"
   ```

   The output must say `64 bit`. If `python` is not recognized, try:

   ```powershell
   py -3 --version
   py -3 -c "import struct; print(struct.calcsize('P') * 8, 'bit')"
   ```

   If neither works, install 64-bit Python from
   <https://www.python.org/downloads/windows/> and enable
   **Add python.exe to PATH** during installation.

4. Install the dependency:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

   If `pip` is missing, run `python -m ensurepip --upgrade` first.

   Or install it directly:

   ```powershell
   python -m pip install pydivert
   ```

   If you use `py`:

   ```powershell
   py -3 -m pip install -r requirements.txt
   ```

5. You do not need to install WinDivert separately. `pydivert` bundles the
   required DLL/driver and loads it while the program runs.

**Note:** if installing `pydivert` fails because Python 3.8 is too old for the
latest wheel, install 64-bit Python 3.10/3.11 and repeat step 4.

### 2.2 WSL 2

**Requirements:**

- **WSL 2** (not WSL 1) with a Linux kernel that supports netfilter NAT.
- Python 3.8+.
- The `iptables` package.
- **Root** privileges — run with `sudo`.
- No `pydivert` and no `pip install` needed.

**Check the WSL version** — run this in **Windows PowerShell**, not inside WSL:

```powershell
wsl -l -v
```

Make sure the `VERSION` column says `2`. If it still says `1`:

```powershell
wsl --set-version <DISTRO-NAME> 2
```

**Install dependencies** — run this inside WSL:

```bash
sudo apt update
sudo apt install -y python3 iptables
```

**Check NAT support:**

```bash
python3 --version
sudo iptables -t nat -L -n
```

If `iptables` successfully lists the `nat` table, the Linux backend is ready.
If it fails, see Troubleshooting.

**If WSL was just updated or NAT is broken**, from PowerShell:

```powershell
wsl --update
wsl --shutdown
```

Then reopen WSL.

### 2.3 Native Linux

**Requirements:**

- A modern Linux distribution with a kernel that supports netfilter NAT.
- Python 3.8+.
- `iptables` (legacy or nft variant).
- **Root** privileges — run with `sudo`.
- No `pydivert` needed.

**Install packages for your distribution:**

```bash
# Debian / Ubuntu / Linux Mint
sudo apt update
sudo apt install -y python3 iptables
```

```bash
# Fedora / RHEL / Rocky / AlmaLinux
sudo dnf install -y python3 iptables
```

```bash
# Arch Linux / Manjaro
sudo pacman -S --needed python iptables
```

```bash
# openSUSE / SLES
sudo zypper install -y python3 iptables
```

**Check NAT support:**

```bash
python3 --version
sudo iptables -t nat -L -n
```

If the `nat` table is listed, the Linux backend is ready. The program
automatically looks for `iptables`, `iptables-legacy`, or `iptables-nft`, so
any variant available and supported by the kernel can be used.

If the netfilter modules are not loaded, try:

```bash
sudo modprobe ip_tables
sudo modprobe iptable_nat
```

On many distributions the modules are loaded automatically or built directly
into the kernel, so `modprobe` may say "not found" even though NAT works. The
real test is still: `sudo iptables -t nat -L -n` succeeds.

**firewalld/nftables note:** if the system uses `firewalld`, iptables-nft rules
may be reset when firewalld reloads. Stop/reload firewalld carefully, or use
`iptables-legacy` if available and consistent with your system policy.

---

## 3. Running the program

### 3.1 Windows

**Easiest method:** right-click `run_windows.bat` → **Run as administrator**.
The launcher uses `python` (or `py -3`); the program itself checks for
Administrator privileges and prints an error if something is wrong.

Or, from PowerShell/CMD already running as Administrator:

```powershell
cd C:\path\to\windivert_redirect
python windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

With no arguments, the program uses:

```text
--from-ip 192.168.0.2
--to-ip  8.8.8.8
```

Example with logging to a file:

```powershell
python windivert_redirect.py --from-ip 192.168.0.23 --to-ip 10.205.0.1 `
    --log-file redirect.log
```

Press **Ctrl+C** to stop.

### 3.2 WSL / Linux

**Easiest method:**

```bash
cd /path/to/windivert_redirect
chmod +x run_linux.sh      # once, especially after extracting a ZIP
./run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

`run_linux.sh` automatically uses `sudo` if you are not root.

Alternative without the launcher:

```bash
sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

If you do not want to rely on the executable bit:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

With no arguments, the default `192.168.0.2 -> 8.8.8.8` also applies.

Press **Ctrl+C** to stop. The iptables rules are removed automatically and a
summary is printed.

### 3.3 More command examples

```bash
# WSL/Linux: redirect 10.0.0.5 -> 10.0.0.9, log to a file
sudo python3 windivert_redirect.py --from-ip 10.0.0.5 --to-ip 10.0.0.9 \
    --log-file redirect.log

# WSL/Linux: print the iptables commands without changing anything
# (no sudo required)
python3 windivert_redirect.py --dry-run

# WSL/Linux: remove leftover rules, e.g. after SIGKILL
sudo python3 windivert_redirect.py --cleanup

# WSL/Linux: also DNAT forwarded packets arriving via PREROUTING
# (only when this machine acts as a router/NAT)
sudo python3 windivert_redirect.py --forwarded \
    --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

```powershell
# Windows: rewrite ALL inbound replies from --to-ip (aggressive)
python windivert_redirect.py --all-inbound `
    --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Platform-specific flags:

- `--all-inbound` — **Windows only**.
- `--forwarded`, `--cleanup`, `--dry-run` — **WSL/Linux only**.

---

## 4. Verification

### 4.1 Check the program without redirecting

**Windows (Administrator):**

```powershell
python windivert_redirect.py --version
python windivert_redirect.py --help
```

**WSL/Linux:**

```bash
python3 windivert_redirect.py --version
python3 windivert_redirect.py --help
python3 windivert_redirect.py --dry-run
```

`--dry-run` only prints the iptables commands and changes nothing.

### 4.2 ICMP / ping test

**Windows:** run the program in one Administrator terminal, then in another
terminal:

```powershell
ping 192.168.0.2
```

**WSL/Linux:** run the program in one terminal, then in another terminal:

```bash
ping -c 3 192.168.0.2
```

Expected:

- ICMP replies still appear to come from `192.168.0.2`;
- the log shows `OUT` and `IN` lines;
- traffic is actually forwarded to `--to-ip`.

### 4.3 Check iptables rules (WSL/Linux)

While the program is running:

```bash
sudo iptables -t nat -S WDNAT_OUT
```

You should see the `WDNAT_OUT` chain with a DNAT rule to `--to-ip`.

If you used `--forwarded`:

```bash
sudo iptables -t nat -S WDNAT_PRE
```

After Ctrl+C, the chain(s) in use must be gone.

### 4.4 TCP/UDP payload test

ICMP alone does not prove that application payloads work. For a positive TCP
test, run a simple server on the machine that is `--to-ip`:

```bash
# On the target machine (--to-ip):
python3 -m http.server 8000
```

Then from the machine running the redirect:

```bash
curl -v http://192.168.0.2:8000/
```

If it works, the HTTP response is received and the application still sees
`192.168.0.2`. For UDP, use a UDP service that is actually running on the
target (for example a DNS server); sending UDP to a closed port only produces
ICMP port unreachable.

---

## 5. Stopping, cleanup, and uninstall

### 5.1 Normal stop

Press **Ctrl+C** in the terminal where the program is running.

- **Windows:** the program stops; there are no permanent firewall rules.
- **WSL/Linux:** the program removes its iptables jump and chains, then prints
  a summary such as:

  ```text
  Selesai. backend=linux-iptables out_packets=2 out_bytes=91 dnat_flows=1 replied_flows=1 (restore oleh conntrack)
  ```

### 5.2 If the process was killed with SIGKILL on WSL/Linux

iptables rules may be left behind. Clean them up with:

```bash
sudo python3 windivert_redirect.py --cleanup
```

Or through the launcher:

```bash
sudo bash run_linux.sh --cleanup
```

Stop any other instance first; only one instance is allowed (lock at
`/run/windivert_redirect.lock`).

### 5.3 Uninstall

The program does **not** create services, cron jobs, startup entries, or
permanent firewall rules.

**Windows:**

```powershell
python -m pip uninstall pydivert
```

Then delete the `windivert_redirect` folder. The WinDivert driver is bundled
with pydivert and loaded while the program is in use; if the driver file is
still locked, restart Windows before deleting the folder.

**WSL/Linux:**

```bash
sudo python3 windivert_redirect.py --cleanup
```

Then delete the project folder. If you want to remove the dependency packages
(only if nothing else uses them):

```bash
sudo apt remove iptables        # Debian/Ubuntu — be careful, many tools use it
sudo dnf remove iptables        # Fedora/RHEL
sudo pacman -Rns iptables       # Arch
```

Python and iptables are usually needed by the system, so deleting the project
folder is normally enough.

---

## CLI options

| Option | Default | Description |
|---|---|---|
| `--from-ip` | `192.168.0.2` | Original destination IP to redirect. |
| `--to-ip` | `8.8.8.8` | Replacement destination IP. |
| `--all-inbound` | off | **Windows only.** Rewrite all inbound packets from `--to-ip`, not just replies to redirected flows. Can interfere with direct connections to `--to-ip`. |
| `--forwarded` | off | **WSL/Linux only.** Also DNAT forwarded packets arriving via `PREROUTING`, not just local traffic (`OUTPUT`). |
| `--cleanup` | off | **WSL/Linux only.** Remove the program's rules/chains and exit. Requires `sudo`. |
| `--dry-run` | off | **WSL/Linux only.** Print the iptables commands; change nothing and do not require `sudo`. |
| `--no-packet-log` | off | Hide per-packet/flow logs; startup, error, and summary logs remain. |
| `--log-level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `--log-file` | none | Also write logs to this file (UTF-8). |
| `--version` | - | Show the program version. |

---

## How it works

### Windows (WinDivert)

1. A single WinDivert handle is opened with this filter:

   ```text
   (outbound and ip.DstAddr == FROM_IP) or
   (inbound  and ip.SrcAddr == TO_IP)
   ```

2. Outbound packets to `FROM_IP`:
   - the flow is recorded (protocol, local IP, local port, remote port),
   - `dst_addr` is rewritten to `TO_IP`,
   - checksums are recalculated,
   - the packet is sent back to the Windows stack.

3. Inbound packets from `TO_IP`:
   - matched against the recorded flow,
   - if matched (or `--all-inbound`), `src_addr` is rewritten to `FROM_IP`,
   - checksums are recalculated, then the packet is sent back.

4. Inbound packets from `TO_IP` that are not replies to a redirected flow are
   passed through unchanged.

### WSL / Linux (iptables + conntrack)

1. The program creates dedicated nat chains:

   ```text
   iptables -t nat -N WDNAT_OUT
   iptables -t nat -A WDNAT_OUT -d FROM_IP -j DNAT --to-destination TO_IP
   iptables -t nat -I OUTPUT 1 -d FROM_IP -j WDNAT_OUT
   ```

   All local traffic (all protocols) destined for `FROM_IP` is DNATed by the
   kernel. Netfilter handles checksums.

2. Conntrack records the DNAT mapping. Replies from `TO_IP` for that flow are
   automatically translated back to `FROM_IP` before reaching the application.
   Direct connections to `TO_IP` (for example normal DNS to `8.8.8.8`) are
   **not** affected.

3. Flow logging reads `/proc/net/nf_conntrack` once per second and logs new
   DNAT flows:

   ```text
   OUT TCP 172.20.1.5:54321 -> 192.168.0.2:8080 | redirect-dst=8.8.8.8
   IN  TCP 8.8.8.8:8080 -> 172.20.1.5:54321 | restore-src=192.168.0.2
   ```

4. On Ctrl+C/SIGTERM, the program removes its jumps and chains. If the process
   was killed with SIGKILL, run `sudo python3 windivert_redirect.py --cleanup`.

Important notes:

- In **WSL**, the rules apply only to processes/traffic **inside WSL**, not to
  Windows applications.
- On **native Linux**, the rules apply to local traffic on that machine (and
  forwarded traffic if `--forwarded` is used).
- `--all-inbound` is not supported on Linux because NAT `INPUT` is not
  processed for replies to flows already tracked by conntrack. The default
  mode already restores replies; rewriting every packet from `TO_IP` would
  require userspace packet rewriting (like WinDivert).
- `--forwarded` is only needed when the machine acts as a router/NAT. Make sure
  IP forwarding is enabled:

  ```bash
  sudo sysctl -w net.ipv4.ip_forward=1
  ```

  and that the surrounding firewall/router permits the traffic.

---

## Example logs

### Windows

```text
12:30:01 INFO    1-to-1 DNAT IPv4 (windivert): 192.168.0.2 -> 8.8.8.8
12:30:01 INFO    pydivert 3.0.0
12:30:01 INFO    Filter: (outbound and ip.DstAddr == 192.168.0.2) or (inbound and ip.SrcAddr == 8.8.8.8)
12:30:05 INFO    OUT TCP 192.168.1.10:52344 -> 192.168.0.2:80 | redirect-dst=8.8.8.8
12:30:05 INFO    IN  TCP 8.8.8.8:80 -> 192.168.1.10:52344 | restore-src=192.168.0.2
```

### WSL / Linux

```text
13:06:43 INFO    1-to-1 DNAT IPv4 (linux iptables): 192.168.0.2 -> 8.8.8.8
13:06:43 INFO    Aturan NAT terpasang. Tekan Ctrl+C untuk berhenti.
13:06:45 INFO    OUT TCP 172.20.1.5:54321 -> 192.168.0.2:8080 | redirect-dst=8.8.8.8
13:06:45 INFO    IN  TCP 8.8.8.8:8080 -> 172.20.1.5:54321 | restore-src=192.168.0.2
13:07:10 INFO    Ctrl+C diterima; membersihkan aturan iptables...
13:07:10 INFO    Selesai. backend=linux-iptables out_packets=2 out_bytes=91 dnat_flows=1 replied_flows=1 (restore oleh conntrack)
```

If `/proc/net/nf_conntrack` cannot be read, the program still runs and records
packet statistics from the iptables counters; per-flow logging is disabled
with an informational message.

---

## Limitations and important notes

- **IPv4 only.** Filters/rules use IPv4; IPv6 is not supported.
- **Windows requires Administrator; WSL/Linux requires root.**
- **Loopback.** DNAT to/from `127.0.0.1` may behave differently on the two
  backends. Windows warns if it detects a local address.
- **ICMP.** Echo request/reply is supported. ICMP error payloads (for example
  destination unreachable) do not have the IP addresses inside the original
  packet rewritten.
- **Protocols with their own integrity.** AH/ESP or protocols with special
  checksums/integrity may fail after IP addresses are rewritten.
- **Fragmentation.** Best-effort; there is no MSS clamping.
- **Connections started before the program.** Flows are only recognized after
  the rules are active. Start the program before making the connection/ping.
- **WSL:** only affects processes inside WSL. Windows applications are not
  affected because the rules live in WSL's Linux network namespace.
- **WSL:** `--all-inbound` is unavailable (see above).
- **Native Linux:** support depends on the kernel and iptables variant. The
  same backend has been tested on WSL 2, but each distribution may differ in
  package names, kernel modules, and firewalld/nftables interaction.
- **Docker/VPN/firewall** may add their own netfilter rules. The program uses
  dedicated chains and `-w 5` to avoid xtables lock conflicts, but other
  policies can still affect the final result.
- **Leftover rules** are only possible if the process was SIGKILLed or the
  machine crashed. Use `--cleanup`.
- **Windows in a VM** or systems with strict antivirus/EDR may reject the
  WinDivert kernel driver.

---

## Troubleshooting

### General: `Permission denied` when running `run_linux.sh`

```bash
chmod +x run_linux.sh
./run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Or directly:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

### General: `run_linux.sh: /usr/bin/env: 'bash\r': No such file or directory`

The launcher was converted to CRLF (Windows) line endings. Fix it:

```bash
sed -i 's/\r$//' run_linux.sh
chmod +x run_linux.sh
```

Or install `dos2unix` and run `dos2unix run_linux.sh`.

### Windows: `pydivert belum terpasang` (pydivert is not installed)

```powershell
python -m pip install pydivert
```

Make sure you are using 64-bit Python and pip from the same environment.

### Windows: `Hak Administrator diperlukan` (Administrator privileges required)

Open PowerShell/CMD with **Run as administrator**, or right-click
`run_windows.bat` → **Run as administrator**.

### Windows: `WinDivertOpen failed` / `Access denied`

- Make sure the terminal is really elevated.
- Make sure `WinDivert64.sys` is not blocked by antivirus/EDR.
- Some VMs do not allow kernel drivers.
- Try restarting Windows after installing pydivert.

### Windows: `python` is not recognized

Use `py -3`, or install Python from python.org and enable
**Add python.exe to PATH**. The `run_windows.bat` launcher automatically tries
`python` and then `py -3`.

### WSL: `Hak root diperlukan` (root privileges required)

Run it with `sudo`:

```bash
sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Or:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

### WSL: `Tidak ada iptables dengan dukungan NAT` (no NAT-capable iptables)

- Make sure `iptables` is installed: `sudo apt install iptables`.
- Check the kernel: `sudo iptables -t nat -L -n`.
- Make sure you are using **WSL 2**, not WSL 1:

  ```powershell
  wsl -l -v
  ```

- Update WSL from PowerShell:

  ```powershell
  wsl --update
  wsl --shutdown
  ```

- If you are using a distro/container without `CAP_NET_ADMIN`, NAT cannot be
  used.

### WSL: per-flow logs do not appear

- Make sure the program is run with `sudo` and `/proc/net/nf_conntrack` exists.
- The message `Log flow via conntrack tidak tersedia` means the file cannot be
  read; DNAT still works and the `out_packets/out_bytes` summary is still
  recorded.
- Try `--log-level DEBUG` for details.

### WSL/Linux: `Instance windivert_redirect lain sedang berjalan` (another instance is running)

Only one instance is allowed (lock at `/run/windivert_redirect.lock`). Stop the
old process or run:

```bash
sudo python3 windivert_redirect.py --cleanup
```

### WSL/Linux: rules are still present after a crash

```bash
sudo python3 windivert_redirect.py --cleanup
```

### Linux: `iptables` is missing or the `nat` table does not exist

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install -y iptables

# Fedora/RHEL
sudo dnf install -y iptables

# Arch
sudo pacman -S --needed iptables
```

If the kernel does not provide `CONFIG_IP_NF_NAT`, use a newer/standard
distribution kernel, or boot a kernel that supports netfilter.

### Linux: using nftables and there is no `iptables`

The program needs an iptables binary. Install the `iptables` package (usually
provides `iptables-nft`) or `iptables-legacy`. Check what is detected:

```bash
command -v iptables iptables-legacy iptables-nft
```

### Linux: firewalld resets the rules

Firewalld may reload nftables/iptables rules. Stop firewalld reloads during
testing, or use `iptables-legacy` if available and consistent with your system
policy. Do not disable a production firewall without understanding the
impact.

### No traffic is captured

- Make sure `--from-ip` is the correct destination.
- Make sure the connection starts **after** the program is running.
- Make sure the application is not using IPv6 (try `curl -4`, `ping -4`, or
  `dig -4`).
- Make sure the `--to-ip` target actually provides the service being tested.
- Try `--log-level DEBUG`.
- On Linux, check the rules while the program is running:

  ```bash
  sudo iptables -t nat -S | grep WDNAT
  ```

### Replies do not come back from `--from-ip`

- On Linux, make sure conntrack is active and no other firewall rule drops
  reply packets.
- On Windows, make sure `--all-inbound` is not used unless it is really needed.
- Test ICMP first, then TCP to a service that is known to be open.

---

## Testing status

The logic and Linux backend were tested on **WSL 2** (Ubuntu 20.04, Microsoft
kernel 6.6) using isolated network namespaces:

- installing and cleaning up iptables rules,
- TCP and UDP DNAT (the client sees replies from `--from-ip`),
- inter-instance locking,
- `--dry-run`, `--cleanup`, `--forwarded`,
- Ctrl+C/SIGTERM shutdown,
- conntrack logging parser (unit test).

Live tests were also performed for ICMP, a TCP handshake, and the UDP error
path. The **native Linux** backend uses the same code and mechanism as WSL,
but has not been tested on a separate distribution in this environment; verify
`sudo iptables -t nat -L -n` on your distro before use.

The **Windows** backend (WinDivert) was not run from WSL because WinDivert can
only run on Windows. Run it yourself on Windows as Administrator and make sure
`pydivert` is installed.

---

## License / responsibility

This script is provided for education and authorized testing. You are fully
responsible for its use and impact. WinDivert, pydivert, iptables, and related
components have their own licenses; see their official documentation.
