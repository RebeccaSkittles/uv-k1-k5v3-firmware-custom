# Firmware images for the XRadio VM

All 54 `.bin` files from the upstream `archive/` folder
(<https://github.com/armel/uv-k1-k5v3-firmware-custom/tree/main/archive>) are
copied here so the VM picker can run them by name.

They include the F4HWN Fusion releases, FieldOps/Labs/Transfer/Service
editions, K1/K5V3 variants and the original Quansheng stock images.

## Companion symbol files

The VM needs a matching `.elf`/`.map` next to an image for the function-level
driver simulation. Currently supplied:

| Image | Symbol file | Status |
| --- | --- | --- |
| `f4hwn.fusion.v7.0.0.bin` | `f4hwn.fusion.v7.0.0.elf` | tested, hardware-peripheral fallback |
| `f4hwn.fusion.v6.3.0.bin` | `f4hwn.fusion.v6.3.0.elf` | tested, symbol path |
| `f4hwn.fusion.v5.0.1.beta.bin` | `f4hwn.fusion.v5.0.1.beta.elf` | paired, symbol path |

To pair another release, check out its tag, build the standard `Fusion`
preset with the ARM GNU toolchain, and copy `build/Fusion/f4hwn.fusion.elf`
here under the same stem as the `.bin`. Example for v6.2.0:

```sh
git fetch upstream refs/tags/v6.2.0:refs/tags/v6.2.0 --depth 1
git worktree add /tmp/uvk-v6.2.0 v6.2.0
cd /tmp/uvk-v6.2.0
cmake --preset Fusion && cmake --build --preset Fusion -j
cp build/Fusion/f4hwn.fusion.elf \
   /path/to/XRadio/firmwares/f4hwn.fusion.v6.2.0.elf
```

Stock Quansheng images have no source or symbol files. They are included for
flashing/UVTools2 use; the VM's no-symbol hardware path is still incomplete.
