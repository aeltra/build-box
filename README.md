# Build Box NG

Build Box manages Aeltra OS build chroots, called targets. It bootstraps a
target from packages and lets unprivileged users log into it, run commands
inside it and build software there.

```
build-box create [OPTIONS] <target-name> <spec> ...
build-box login <target-name>
build-box run <target-name> -- <command> ...
build-box list
build-box delete <target-name> ...
```

Type `build-box <command> --help` for the options of each command.

## How it works

Each user's targets live below `/var/lib/build-box/users/<uid>/targets`.
Entering a target needs a few mounts: `dev`, `proc` and `sys`, and the
user's real home on `/home/<user>/RealHome`, next to a home of the target's
own. `dev` is the host's `/dev`, with a `/dev/shm` and a `/dev/pts` that
belong to the target: its sessions see neither the shared memory objects nor
the terminals of the host. The mounts are made by `build-box-do`, a small
setuid root helper. It only works for members of the group `build-box`,
never for root, and only on the caller's own targets.

A target has the file `/etc/target`, written before the first package is
installed. It names the target and its machine, and it is what makes aept
install the variant of the C library with the exec redirect
(`musl-libc-bbox` in place of `musl-libc`, `libc6-bbox` in place of
`libc6`): a program that runs a common tool by its path below `/usr`, such
as `/bin/sh` or `/usr/bin/sed`, gets the native one of the tools folder in
place of the emulated one of the target. The packages built in a target
depend on the clean C library all the same, and install on any other
system.

## Requirements

- Linux 5.8 or newer is recommended. On older kernels, a target's `proc`
  shows the same processes as the host's `/proc`, instead of only the
  user's own. This concerns, for example, Debian 10, Ubuntu 20.04 without
  the HWE kernel, RHEL 8, and old LTS kernels on rolling distributions.
- The user must be a member of the group `build-box`.
- `qemu-user-binfmt`, to work in targets of a foreign architecture.

## License

MIT, see [LICENSE](LICENSE).
