# MingoVM 0.1.0

A native desktop virtual machine manager written in Memingo and compiled to
portable Memingo bytecode by MGOA. QEMU is the external engine. The OS process,
storage, Unix socket and Tk widget APIs are general-purpose runtime primitives;
machine profiles, QEMU argv, QMP sessions, UI and snapshot policy are in
`main.mgo`.

## Install on AnduinOS

```sh
memingo update-self
hash -r
sudo apt install python3-tk qemu-utils qemu-system-x86 qemu-system-gui
# Optional emulation engines:
sudo apt install qemu-system-arm qemu-system-misc qemu-system-ppc
# Optional native rasterizer for SVG icons:
sudo apt install python3-gi gir1.2-gdkpixbuf-2.0 librsvg2-common
mgoa install mingovm
mingovm
```

The executable and desktop menu entry are installed by MGOA. The program is
compiled at installation time to `.mgc` and executed by the Memingo VM.
No Python application source or custom Python QEMU wrapper is included.

## Operations

- Create, edit, duplicate (without sharing the writable disk) and remove
  named virtual machine configurations. Removing a profile never deletes disks.
- x86_64, i386, aarch64, arm, riscv64 and ppc64 machine presets.
- Auto/KVM/TCG acceleration, RAM and vCPU settings, GTK or SDL QEMU display,
  optional headless mode, NAT/user networking or networking disabled.
- Create sparse QCOW2 disks, attach existing QCOW2 or raw files, mount local
  ISO files, configure firmware, direct-boot kernel/initrd and kernel arguments.
- QMP pause, resume, reset, normal shutdown request, force power-off and status.
  Closing the manager can leave the separate QEMU processes running; reopening
  reconnects over their private local sockets.
- List, create and restore QCOW2 disk snapshots while a VM is powered off.
  These are disk snapshots, not live RAM checkpoints.
- Inspect exact launch argument arrays, host/QEMU diagnostics and QEMU logs.

For the ThinkPad E430, begin with an x86_64 guest, 1024 MiB RAM and one vCPU;
use Auto acceleration. KVM requires CPU/BIOS virtualization and access to
`/dev/kvm`; other architectures use TCG and will be slower. No privileged
commands are run automatically and no OS images are downloaded by the app.
Install a guest from a compatible ISO you choose. ARM/RISC-V/PPC images are
not interchangeable with x86 installers; non-x86 systems may require their own
firmware, kernel or disk image. AArch64 firmware is commonly provided by
`qemu-efi-aarch64` and ARM firmware by `qemu-efi-arm`.
QEMU opens its own guest display window, not an embedded desktop. Headless
guests currently have no integrated serial console or remote display.
No GPU/USB passthrough, bridged networking, live migration or libvirt backend.

State and managed disks live under `${XDG_DATA_HOME:-~/.local/share}/mingovm`.
MGOA uninstall removes the launcher and icon, not this data directory. Keep
backups before restoring snapshots or attaching writable disk images.

```sh
mingovm --doctor
mingovm --list
mingovm --self-test
memingo compile main.mgo -o app.mgc
memingo run-bytecode --project . app.mgc --self-test
```
