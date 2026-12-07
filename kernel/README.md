# Kernel reference

The verified Android Common Kernel source and toolchain identities are pinned in `config/tools.lock.json`. See `docs/kernel-source-investigation.md` for the exact source match and ABI requirements. Store boot images and extracted modules under ignored `work/` and `inputs/`. Future source changes belong here once the source-built baseline passes module and hardware checks.
