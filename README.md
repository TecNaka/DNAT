# windivert_redirect.py

**Bahasa Indonesia** | [English](README.en.md)

Program Python **1-to-1 destination NAT (DNAT) IPv4** yang membelokkan semua
trafik menuju `--from-ip` ke `--to-ip`, lalu memulihkan alamat sumber balasan
agar aplikasi pengirim tetap melihat balasan dari `--from-ip`.

Program ini dapat berjalan di **Windows**, **WSL 2**, dan **Linux native**.
Tidak ada installer khusus: program berupa script portabel, dan satu-satunya
yang perlu dipasang adalah dependensi platform (Python, pydivert di Windows,
atau iptables di Linux/WSL).

| Platform | Backend | Status | Hak akses |
|---|---|---|---|
| Windows 10/11 64-bit | pydivert / WinDivert | Didukung | Administrator |
| WSL 2 (Ubuntu 20.04+ sudah diuji) | iptables + conntrack | Diuji end-to-end | `sudo` / root |
| Linux native (distro modern) | iptables + conntrack | Didukung — backend sama dengan WSL | `sudo` / root |

Yang **tidak** didukung: WSL 1, macOS, dan IPv6.

**Gunakan hanya pada sistem/jaringan yang Anda miliki atau yang Anda punya izin
untuk mengujinya.**

> WinDivert adalah driver kernel Windows dan **tidak bisa** dijalankan di dalam
> WSL. Karena itu:
>
> - di **Windows**, program memakai pydivert/WinDivert;
> - di **WSL dan Linux native**, program memakai netfilter Linux (iptables +
>   conntrack).
>
> Hasil akhirnya sama. Di WSL, aturan hanya berada di dalam WSL dan tidak
> menyentuh aplikasi Windows.

---

## Struktur folder

```text
windivert_redirect/
├── windivert_redirect.py   # program utama (Windows + WSL/Linux)
├── README.md               # dokumentasi Bahasa Indonesia
├── README.en.md            # dokumentasi Bahasa Inggris
├── requirements.txt        # dependensi Windows (pydivert)
├── run_windows.bat         # launcher Windows (butuh Administrator)
└── run_linux.sh            # launcher WSL/Linux (sudo otomatis)
```

Semua contoh perintah di bawah diasumsikan dijalankan **dari dalam folder
`windivert_redirect/`**, kecuali perintah yang memang dijalankan dari Windows
PowerShell atau dari komputer lain.

---

## 1. Download / mendapatkan program

Program ini **tidak diunduh dari package manager** dan tidak memiliki
installer. Yang dimaksud "download" di sini adalah menyalin folder
`windivert_redirect/` (atau arsip ZIP-nya) ke komputer yang akan dipakai.

### 1.1 Dari WSL ke Windows

Cara paling praktis: dari dalam folder project, jalankan:

```bash
explorer.exe .
```

Perintah itu membuka folder project di Windows Explorer. Copy folder tersebut
ke Desktop atau lokasi lain di Windows.

Alternatif copy lewat terminal — dari folder induk project:

```bash
cp -r windivert_redirect /mnt/c/Users/<USER-WINDOWS>/Desktop/
```

Ganti `<USER-WINDOWS>` dengan username Windows Anda. Jika lupa:

```bash
cmd.exe /c echo %USERPROFILE%
```

### 1.2 Membuat ZIP (opsional, memudahkan transfer)

Dari folder induk project. Jika masih berada di dalam folder
`windivert_redirect/`, jalankan `cd ..` lebih dahulu, lalu:

```bash
zip -r windivert_redirect.zip windivert_redirect \
    -x 'windivert_redirect/__pycache__/*' 'windivert_redirect/*.pyc'
```

ZIP akan berada di folder induk yang sama dengan folder project. Jika `zip`
belum terpasang:

```bash
sudo apt update && sudo apt install -y zip
```

Jika ZIP sudah disertakan bersama project, letaknya di folder induk yang sama
dengan folder `windivert_redirect/`.

### 1.3 Mengirim ke komputer Linux lain

Cara paling mudah: buat ZIP, lalu kirim dengan `scp`:

```bash
scp windivert_redirect.zip user@<IP-LINUX>:~/
```

Kemudian di komputer Linux tujuan:

```bash
unzip windivert_redirect.zip
cd windivert_redirect
chmod +x run_linux.sh
```

Bisa juga mengirim folder langsung:

```bash
scp -r windivert_redirect user@<IP-LINUX>:~/
```

atau memakai `rsync`:

```bash
rsync -av windivert_redirect/ user@<IP-LINUX>:~/windivert_redirect/
```

### 1.4 Jika menerima ZIP

**Windows:**

1. Klik kanan `windivert_redirect.zip`.
2. Pilih **Extract All...**.
3. Buka folder hasil ekstrak.

**Linux/WSL:**

```bash
unzip windivert_redirect.zip
cd windivert_redirect
chmod +x run_linux.sh
```

Jika `unzip` belum ada:

```bash
sudo apt update && sudo apt install -y unzip   # Debian/Ubuntu
```

### 1.5 Jika project dibagikan sebagai repository Git

```bash
git clone <URL-REPOSITORY>
cd windivert_redirect
```

Ganti `<URL-REPOSITORY>` dengan URL repository yang diberikan. Jika Anda hanya
menerima folder/ZIP, langkah ini tidak perlu.

---

## 2. Instalasi dependensi

### 2.1 Windows 10/11

**Yang dibutuhkan:**

- Windows 10/11 **64-bit**.
- Python **64-bit** versi 3.8 atau lebih baru (disarankan 3.10+).
- Hak **Administrator**.
- Paket `pydivert` (sudah mencakup `WinDivert.dll` dan driver
  `WinDivert64.sys`).

**Langkah:**

1. Buka PowerShell atau CMD **sebagai Administrator**.

2. Masuk ke folder project:

   ```powershell
   cd C:\path\ke\windivert_redirect
   ```

3. Cek Python:

   ```powershell
   python --version
   python -c "import struct; print(struct.calcsize('P') * 8, 'bit')"
   ```

   Hasil harus `64 bit`. Jika `python` tidak dikenal, coba:

   ```powershell
   py -3 --version
   py -3 -c "import struct; print(struct.calcsize('P') * 8, 'bit')"
   ```

   Jika tetap tidak ada, install Python 64-bit dari
   <https://www.python.org/downloads/windows/> dan centang
   **Add python.exe to PATH** saat instalasi.

4. Install dependensi:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

   Jika `pip` belum tersedia, jalankan `python -m ensurepip --upgrade` lebih
   dahulu.

   Atau langsung:

   ```powershell
   python -m pip install pydivert
   ```

   Jika memakai `py`:

   ```powershell
   py -3 -m pip install -r requirements.txt
   ```

5. Tidak perlu menginstal WinDivert secara terpisah. `pydivert` membawa
   DLL/driver yang diperlukan dan memuatnya saat program berjalan.

**Catatan:** jika instalasi `pydivert` gagal karena Python 3.8 terlalu lama
untuk wheel terbaru, install Python 3.10/3.11 **64-bit** lalu ulangi langkah 4.

### 2.2 WSL 2

**Yang dibutuhkan:**

- **WSL 2** (bukan WSL 1) dengan kernel Linux yang mendukung netfilter NAT.
- Python 3.8+.
- Paket `iptables`.
- Hak **root** — jalankan dengan `sudo`.
- Tidak perlu `pydivert` dan tidak perlu `pip install` apa pun.

**Cek versi WSL** — jalankan di **PowerShell Windows**, bukan di dalam WSL:

```powershell
wsl -l -v
```

Pastikan kolom `VERSION` bernilai `2`. Jika masih `1`:

```powershell
wsl --set-version <NAMA-DISTRO> 2
```

**Install dependensi** — jalankan di dalam WSL:

```bash
sudo apt update
sudo apt install -y python3 iptables
```

**Cek dukungan NAT:**

```bash
python3 --version
sudo iptables -t nat -L -n
```

Jika perintah `iptables` berhasil menampilkan tabel `nat`, backend Linux siap
dipakai. Jika gagal, lihat bagian Troubleshooting.

**Jika WSL baru di-update atau NAT bermasalah**, dari PowerShell:

```powershell
wsl --update
wsl --shutdown
```

Lalu buka kembali WSL.

### 2.3 Linux native

**Yang dibutuhkan:**

- Distro Linux modern dengan kernel yang mendukung netfilter NAT.
- Python 3.8+.
- `iptables` (varian legacy maupun nft).
- Hak **root** — jalankan dengan `sudo`.
- Tidak perlu `pydivert`.

**Install paket sesuai distro:**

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

**Cek dukungan NAT:**

```bash
python3 --version
sudo iptables -t nat -L -n
```

Jika tabel `nat` tampil, backend Linux siap. Program otomatis mencari
`iptables`, `iptables-legacy`, atau `iptables-nft` — jadi varian mana pun yang
tersedia dan didukung kernel bisa dipakai.

Jika modul netfilter belum termuat, coba:

```bash
sudo modprobe ip_tables
sudo modprobe iptable_nat
```

Pada banyak distro modul sudah dimuat otomatis atau dibangun langsung ke
kernel, sehingga perintah `modprobe` bisa saja mengatakan "not found" padahal
NAT tetap bekerja. Patokannya tetap: `sudo iptables -t nat -L -n` berhasil.

**Catatan firewalld/nftables:** jika sistem memakai `firewalld`, aturan
iptables-nft bisa ikut ter-reset saat firewalld di-reload. Hentikan/reload
firewalld dengan hati-hati, atau gunakan `iptables-legacy` jika tersedia.

---

## 3. Menjalankan program

### 3.1 Windows

**Cara paling mudah:** klik kanan `run_windows.bat` → **Run as administrator**.
Launcher memakai `python` (atau `py -3`); program akan mengecek hak
Administrator dan menampilkan pesan jika terjadi kesalahan.

Atau dari PowerShell/CMD yang sudah dijalankan sebagai Administrator:

```powershell
cd C:\path\ke\windivert_redirect
python windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Tanpa argumen, program memakai default:

```text
--from-ip 192.168.0.2
--to-ip  8.8.8.8
```

Contoh dengan log ke file:

```powershell
python windivert_redirect.py --from-ip 192.168.0.23 --to-ip 10.205.0.1 `
    --log-file redirect.log
```

Tekan **Ctrl+C** untuk berhenti.

### 3.2 WSL / Linux

**Cara paling mudah:**

```bash
cd /path/ke/windivert_redirect
chmod +x run_linux.sh      # cukup sekali, terutama setelah ekstrak ZIP
./run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

`run_linux.sh` otomatis memakai `sudo` jika Anda bukan root.

Alternatif tanpa launcher:

```bash
sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Jika tidak ingin bergantung pada bit executable:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Tanpa argumen, default `192.168.0.2 -> 8.8.8.8` juga berlaku.

Tekan **Ctrl+C** untuk berhenti. Aturan iptables dibersihkan otomatis dan
ringkasan statistik dicetak.

### 3.3 Contoh perintah lain

```bash
# WSL/Linux: redirect 10.0.0.5 -> 10.0.0.9, log ke file
sudo python3 windivert_redirect.py --from-ip 10.0.0.5 --to-ip 10.0.0.9 \
    --log-file redirect.log

# WSL/Linux: tampilkan perintah iptables tanpa mengubah apa pun
# (tidak perlu sudo)
python3 windivert_redirect.py --dry-run

# WSL/Linux: bersihkan aturan yang tertinggal, misalnya setelah SIGKILL
sudo python3 windivert_redirect.py --cleanup

# WSL/Linux: juga DNAT paket forwarded yang masuk lewat PREROUTING
# (hanya jika mesin dipakai sebagai router/NAT)
sudo python3 windivert_redirect.py --forwarded \
    --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

```powershell
# Windows: tulis ulang SEMUA balasan dari --to-ip (agresif)
python windivert_redirect.py --all-inbound `
    --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Perbedaan flag per platform:

- `--all-inbound` — **Windows saja**.
- `--forwarded`, `--cleanup`, `--dry-run` — **WSL/Linux saja**.

---

## 4. Verifikasi

### 4.1 Cek program tanpa menjalankan redirect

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

`--dry-run` hanya menampilkan perintah iptables dan tidak mengubah apa pun.

### 4.2 Tes ICMP / ping

**Windows:** jalankan program di satu terminal Administrator, lalu di terminal
lain:

```powershell
ping 192.168.0.2
```

**WSL/Linux:** jalankan program di satu terminal, lalu di terminal lain:

```bash
ping -c 3 192.168.0.2
```

Yang diharapkan:

- balasan ICMP tetap terlihat berasal dari `192.168.0.2`;
- log menampilkan baris `OUT` dan `IN`;
- trafik benar-benar diteruskan ke `--to-ip`.

### 4.3 Cek aturan iptables (WSL/Linux)

Saat program berjalan:

```bash
sudo iptables -t nat -S WDNAT_OUT
```

Akan terlihat chain `WDNAT_OUT` dengan aturan DNAT ke `--to-ip`.

Jika memakai `--forwarded`:

```bash
sudo iptables -t nat -S WDNAT_PRE
```

Setelah Ctrl+C, chain yang dipakai harus sudah hilang.

### 4.4 Tes payload TCP/UDP

ICMP saja tidak membuktikan payload aplikasi ikut benar. Untuk tes TCP yang
positif, jalankan server sederhana di mesin yang menjadi `--to-ip`:

```bash
# Di mesin target (--to-ip):
python3 -m http.server 8000
```

Lalu dari mesin yang menjalankan redirect:

```bash
curl -v http://192.168.0.2:8000/
```

Jika berhasil, balasan HTTP diterima dan aplikasi tetap melihat alamat
`192.168.0.2`. Untuk UDP, gunakan layanan UDP yang memang aktif di target
(misalnya DNS server); mengirim UDP ke port yang tertutup hanya akan
menghasilkan ICMP port unreachable.

---

## 5. Berhenti, cleanup, dan uninstall

### 5.1 Berhenti normal

Tekan **Ctrl+C** di terminal tempat program berjalan.

- **Windows:** program berhenti; tidak ada aturan firewall permanen.
- **WSL/Linux:** program menghapus jump dan chain iptables miliknya, lalu
  mencetak ringkasan seperti:

  ```text
  Selesai. backend=linux-iptables out_packets=2 out_bytes=91 dnat_flows=1 replied_flows=1 (restore oleh conntrack)
  ```

### 5.2 Jika proses mati paksa (SIGKILL) di WSL/Linux

Aturan iptables bisa tertinggal. Bersihkan dengan:

```bash
sudo python3 windivert_redirect.py --cleanup
```

Atau lewat launcher:

```bash
sudo bash run_linux.sh --cleanup
```

Hentikan instance lain terlebih dahulu; hanya satu instance yang diizinkan
(lock di `/run/windivert_redirect.lock`).

### 5.3 Uninstall

Program ini **tidak** membuat service, cron, startup entry, atau aturan
firewall permanen.

**Windows:**

```powershell
python -m pip uninstall pydivert
```

Lalu hapus folder `windivert_redirect`. Driver WinDivert dibawa oleh pydivert
dan dimuat saat program dipakai; jika file driver masih terkunci, restart
Windows sebelum menghapus folder.

**WSL/Linux:**

```bash
sudo python3 windivert_redirect.py --cleanup
```

Lalu hapus folder project. Jika ingin menghapus paket dependensi (hanya jika
tidak dipakai program lain):

```bash
sudo apt remove iptables        # Debian/Ubuntu — hati-hati, banyak tool memakainya
sudo dnf remove iptables        # Fedora/RHEL
sudo pacman -Rns iptables       # Arch
```

Python dan iptables umumnya dibutuhkan sistem, jadi biasanya cukup dihapus
folder project-nya saja.

---

## Opsi CLI

| Opsi | Default | Keterangan |
|---|---|---|
| `--from-ip` | `192.168.0.2` | IP tujuan awal yang dibelokkan. |
| `--to-ip` | `8.8.8.8` | IP tujuan pengganti. |
| `--all-inbound` | nonaktif | **Windows saja.** Tulis ulang semua inbound dari `--to-ip`, bukan hanya balasan flow yang di-redirect. Dapat mengganggu koneksi langsung ke `--to-ip`. |
| `--forwarded` | nonaktif | **WSL/Linux saja.** Juga DNAT paket forwarded yang masuk lewat `PREROUTING`, bukan hanya trafik lokal (`OUTPUT`). |
| `--cleanup` | nonaktif | **WSL/Linux saja.** Hapus aturan/chain milik program lalu keluar. Perlu `sudo`. |
| `--dry-run` | nonaktif | **WSL/Linux saja.** Tampilkan perintah iptables; tidak mengubah apa pun dan tidak perlu `sudo`. |
| `--no-packet-log` | nonaktif | Sembunyikan log per paket/flow; tetap log startup, error, dan ringkasan. |
| `--log-level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, atau `CRITICAL`. |
| `--log-file` | tidak ada | Simpan log ke file (UTF-8). |
| `--version` | - | Tampilkan versi program. |

---

## Cara kerja

### Windows (WinDivert)

1. Satu handle WinDivert dibuka dengan filter:

   ```text
   (outbound and ip.DstAddr == FROM_IP) or
   (inbound  and ip.SrcAddr == TO_IP)
   ```

2. Paket outbound ke `FROM_IP`:
   - flow dicatat (protokol, IP lokal, port lokal, port remote),
   - `dst_addr` diubah menjadi `TO_IP`,
   - checksum dihitung ulang,
   - paket dikirim kembali ke stack Windows.

3. Paket inbound dari `TO_IP`:
   - dicocokkan dengan flow yang sudah dicatat,
   - jika cocok (atau `--all-inbound`), `src_addr` diubah menjadi `FROM_IP`,
   - checksum dihitung ulang, lalu dikirim kembali.

4. Inbound dari `TO_IP` yang bukan balasan flow redirect diteruskan apa adanya.

### WSL / Linux (iptables + conntrack)

1. Program membuat chain nat khusus:

   ```text
   iptables -t nat -N WDNAT_OUT
   iptables -t nat -A WDNAT_OUT -d FROM_IP -j DNAT --to-destination TO_IP
   iptables -t nat -I OUTPUT 1 -d FROM_IP -j WDNAT_OUT
   ```

   Semua trafik lokal (semua protokol) yang menuju `FROM_IP` di-DNAT oleh
   kernel. Checksum ditangani netfilter.

2. Conntrack mencatat mapping DNAT. Balasan dari `TO_IP` untuk flow tersebut
   otomatis dikembalikan ke `FROM_IP` sebelum sampai ke aplikasi. Koneksi
   langsung ke `TO_IP` (misalnya DNS normal ke `8.8.8.8`) **tidak** ikut
   berubah.

3. Logging flow membaca `/proc/net/nf_conntrack` setiap detik dan mencatat
   flow DNAT baru:

   ```text
   OUT TCP 172.20.1.5:54321 -> 192.168.0.2:8080 | redirect-dst=8.8.8.8
   IN  TCP 8.8.8.8:8080 -> 172.20.1.5:54321 | restore-src=192.168.0.2
   ```

4. Saat Ctrl+C/SIGTERM, jump dan chain milik program dihapus. Jika proses mati
   paksa (SIGKILL), jalankan `sudo python3 windivert_redirect.py --cleanup`.

Catatan penting:

- Di **WSL**, aturan hanya berlaku untuk proses/trafik **di dalam WSL**, bukan
  aplikasi Windows.
- Di **Linux native**, aturan berlaku untuk trafik lokal mesin tersebut
  (dan trafik forwarded jika `--forwarded` dipakai).
- `--all-inbound` tidak didukung di Linux karena NAT `INPUT` tidak diproses
  untuk balasan flow yang sudah dilacak conntrack. Mode default sudah
  memulihkan balasan; untuk menulis ulang semua paket dari `TO_IP` diperlukan
  packet rewriting userspace (seperti WinDivert).
- `--forwarded` hanya diperlukan jika mesin dipakai sebagai router/NAT. Pastikan
  IP forwarding aktif:

  ```bash
  sudo sysctl -w net.ipv4.ip_forward=1
  ```

  dan firewall/router di sekitarnya mengizinkan trafik tersebut.

---

## Contoh log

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

Jika `/proc/net/nf_conntrack` tidak dapat dibaca, program tetap berjalan dan
mencatat statistik paket dari counter iptables; log per flow dinonaktifkan
dengan pesan informasi.

---

## Keterbatasan dan catatan penting

- **IPv4 saja.** Filter/aturan memakai IPv4; IPv6 tidak didukung.
- **Windows butuh Administrator; WSL/Linux butuh root.**
- **Loopback.** DNAT ke/dari `127.0.0.1` bisa berperilaku berbeda di kedua
  backend. Windows memberi peringatan jika mendeteksi alamat lokal.
- **ICMP.** Echo request/reply didukung. Payload ICMP error (misalnya
  destination unreachable) tidak diubah alamat IP di dalam paket aslinya.
- **Protokol dengan integritas sendiri.** AH/ESP atau protokol yang memakai
  checksum/integrity khusus bisa gagal setelah alamat IP diubah.
- **Fragmentasi.** Best-effort; tidak ada MSS clamping.
- **Koneksi yang sudah berjalan sebelum program dimulai.** Flow hanya dikenali
  setelah aturan aktif. Mulai program sebelum melakukan koneksi/ping.
- **WSL:** hanya memengaruhi proses di dalam WSL. Aplikasi Windows tidak
  terpengaruh karena aturan berada di namespace jaringan Linux WSL.
- **WSL:** `--all-inbound` tidak tersedia (lihat penjelasan di atas).
- **Linux native:** dukungan bergantung pada kernel dan varian iptables. Backend
  yang sama sudah diuji di WSL 2, tetapi setiap distro bisa berbeda dalam nama
  paket, modul kernel, dan interaksi dengan firewalld/nftables.
- **Docker/VPN/firewall** dapat menambah aturan netfilter sendiri. Program
  memakai chain terpisah dan `-w 5` agar tidak bentrok dengan xtables lock,
  tetapi kebijakan lain tetap bisa memengaruhi hasil akhir.
- **Aturan tertinggal** hanya mungkin jika proses di-SIGKILL atau mesin mati
  mendadak. Gunakan `--cleanup`.
- **Windows di VM** atau sistem dengan antivirus/EDR ketat bisa menolak driver
  kernel WinDivert.

---

## Troubleshooting

### Umum: `Permission denied` saat menjalankan `run_linux.sh`

```bash
chmod +x run_linux.sh
./run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Atau langsung:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

### Umum: `run_linux.sh: /usr/bin/env: 'bash\r': No such file or directory`

File launcher terubah ke format CRLF (Windows). Perbaiki:

```bash
sed -i 's/\r$//' run_linux.sh
chmod +x run_linux.sh
```

Atau install `dos2unix` lalu jalankan `dos2unix run_linux.sh`.

### Windows: `pydivert belum terpasang`

```powershell
python -m pip install pydivert
```

Pastikan memakai Python 64-bit dan pip dari environment yang sama.

### Windows: `Hak Administrator diperlukan`

Buka PowerShell/CMD dengan **Run as administrator**, atau klik kanan
`run_windows.bat` → **Run as administrator**.

### Windows: `WinDivertOpen failed` / `Access denied`

- Pastikan terminal benar-benar elevated.
- Pastikan `WinDivert64.sys` tidak diblokir antivirus/EDR.
- Beberapa VM tidak mengizinkan driver kernel.
- Coba restart Windows setelah instalasi pydivert.

### Windows: `python` tidak dikenal

Gunakan `py -3`, atau install Python dari python.org dan centang
**Add python.exe to PATH**. Launcher `run_windows.bat` otomatis mencoba
`python` lalu `py -3`.

### WSL: `Hak root diperlukan`

Jalankan dengan `sudo`:

```bash
sudo python3 windivert_redirect.py --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

Atau:

```bash
sudo bash run_linux.sh --from-ip 192.168.0.2 --to-ip 8.8.8.8
```

### WSL: `Tidak ada iptables dengan dukungan NAT`

- Pastikan `iptables` terpasang: `sudo apt install iptables`.
- Cek kernel: `sudo iptables -t nat -L -n`.
- Pastikan memakai **WSL 2**, bukan WSL 1:

  ```powershell
  wsl -l -v
  ```

- Update WSL dari PowerShell:

  ```powershell
  wsl --update
  wsl --shutdown
  ```

- Jika memakai distro/container tanpa `CAP_NET_ADMIN`, NAT tidak bisa dipakai.

### WSL: log per flow tidak muncul

- Pastikan dijalankan dengan `sudo` dan `/proc/net/nf_conntrack` ada.
- Pesan `Log flow via conntrack tidak tersedia` berarti file tidak bisa dibaca;
  DNAT tetap berjalan dan ringkasan `out_packets/out_bytes` tetap dicatat.
- Coba `--log-level DEBUG` untuk detail.

### WSL/Linux: `Instance windivert_redirect lain sedang berjalan`

Hanya satu instance yang diizinkan (lock di `/run/windivert_redirect.lock`).
Hentikan proses lama atau jalankan:

```bash
sudo python3 windivert_redirect.py --cleanup
```

### WSL/Linux: aturan masih ada setelah crash

```bash
sudo python3 windivert_redirect.py --cleanup
```

### Linux: `iptables` tidak ada atau tabel `nat` tidak ditemukan

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install -y iptables

# Fedora/RHEL
sudo dnf install -y iptables

# Arch
sudo pacman -S --needed iptables
```

Jika kernel tidak menyediakan `CONFIG_IP_NF_NAT`, gunakan kernel distro yang
lebih baru/standar, atau boot ke kernel yang mendukung netfilter.

### Linux: memakai nftables dan tidak ada `iptables`

Program membutuhkan binary iptables. Install paket `iptables` (biasanya
menyediakan `iptables-nft`) atau `iptables-legacy`. Cek yang terdeteksi:

```bash
command -v iptables iptables-legacy iptables-nft
```

### Linux: firewalld mereset aturan

Firewalld dapat memuat ulang aturan nftables/iptables. Hentikan reload
firewalld selama pengujian, atau gunakan `iptables-legacy` jika tersedia dan
sesuai dengan kebijakan sistem. Jangan menonaktifkan firewall produksi tanpa
memahami dampaknya.

### Tidak ada trafik yang tertangkap

- Pastikan `--from-ip` adalah tujuan yang benar.
- Pastikan koneksi dimulai **setelah** program berjalan.
- Pastikan aplikasi tidak memakai IPv6 (coba `curl -4`, `ping -4`, atau
  `dig -4`).
- Pastikan target `--to-ip` benar-benar menyediakan layanan yang dites.
- Coba `--log-level DEBUG`.
- Di Linux, cek aturan saat program berjalan:

  ```bash
  sudo iptables -t nat -S | grep WDNAT
  ```

### Balasan tidak kembali ke `--from-ip`

- Di Linux, pastikan conntrack aktif dan tidak ada aturan firewall lain yang
  men-drop paket balasan.
- Di Windows, pastikan `--all-inbound` tidak dipakai kecuali memang diperlukan.
- Coba tes ICMP dulu, lalu TCP ke layanan yang diketahui terbuka.

---

## Status pengujian

Logika dan backend Linux diuji di **WSL 2** (Ubuntu 20.04, kernel 6.6
Microsoft) menggunakan namespace jaringan terisolasi:

- pemasangan dan pembersihan aturan iptables,
- DNAT TCP dan UDP (client melihat balasan dari `--from-ip`),
- lock antar-instance,
- `--dry-run`, `--cleanup`, `--forwarded`,
- shutdown Ctrl+C/SIGTERM,
- parser logging conntrack (unit test).

Uji live juga dilakukan untuk ICMP, TCP handshake, dan jalur error UDP.
Backend **Linux native** memakai kode dan mekanisme yang sama dengan WSL,
tetapi belum diuji pada distro terpisah di lingkungan ini; verifikasi
`sudo iptables -t nat -L -n` di distro Anda sebelum dipakai.

Backend **Windows** (WinDivert) tidak dijalankan dari WSL karena WinDivert
hanya bisa berjalan di Windows. Jalankan sendiri di Windows sebagai
Administrator dan pastikan `pydivert` terpasang.

---

## Lisensi / tanggung jawab

Script ini disediakan untuk edukasi dan pengujian yang sah. Anda bertanggung
jawab penuh atas penggunaan dan dampaknya. WinDivert, pydivert, iptables, dan
komponen terkait memiliki lisensi masing-masing; lihat dokumentasi resminya.
