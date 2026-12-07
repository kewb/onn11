# Donor odm audio: what the supplied "Pad 4" odm.img contains (2026-12-06)

Input: `inputs/donor/odm/odm.img` (owner-supplied, EROFS, sha256 `6cb2674c8ed08defd8259c93a62c144264241a5274c223f556077c9eaed3afbf`).
Extracted to `work/donor-odm/odm` (3130 files). The audio subset is in `work/donor-odm-audio/` (gitignored, proprietary; not for redistribution).

## Identity: this is NOT the Pad 4 odm

`odm/build.prop`: `ro.build.product=OPD2203`, `ro.build.display.id=OPD2203_11_A.01`, `ro.soc.model=MT6983`, `ro.build.kernel.id=5.10.209`, EROFS created 2025-02-14.
OPD2203 is the **original OnePlus Pad** (MediaTek Dimensity 9000), not the Pad 4 (OPD2514, Qualcomm). The AudioX effect (UUID `41f6c0f4-…`) that ColorOS 17's AudioxService wants is **not in this image** (no file contains the UUID). That gap remains open.

## Speaker tuning found

The OnePlus Pad's speaker tuning is **Dolby Atmos (DAX 3, OPLUS software build "_sp")**, not an OPLUS-specific effect.

| What | Path (in odm) | Usable on onn.? |
|---|---|---|
| Dolby DAX tuning, 26 `<tuning>` blocks | `etc/dolby/multimedia_dolby_dax_default.xml` | Software post-process; see below |
| Speaker tunings | `speaker_music`, `speaker_FPS`, `speaker_MOBA` (stereo, 48 kHz, `internal_speaker`) | Curves fitted to OnePlus Pad speakers |
| Profiles | Dynamic, Movie, Music, Game1, Game2, Voice, … with speaker/headphone/other endpoint data, IEQ presets (detailed/balanced/warm), 11 GEQ presets | Speaker-independent |
| Dolby engine | `lib64/soundfx/libswdap_sp.so` (UUID `9d4921da-…`), `libdlbvol_sp.so`, `libswgamedap_sp.so`, `libswspatializer.so` + `libdapparamstorage_sp`, `libdlbpreg_sp`, `libspatializerparamstorage`, `libdlbdsservice_sp`, HIDL `vendor.dolby_sp.hardware.dmssp@2.0` service | All in this odm; deps resolve within odm + standard libs |
| OPLUS upmixer | `lib64/soundfx/liboplusupmixeffect.so` (UUID `7cfe368c-…`) | Only standard libs needed |
| Effects config | `etc/audio_effects.xml` (DAP/DVL listeners on music, assistant, ring, alarm, notification) | Reference |
| NXP TFA98xx smart-amp | `etc/audio/smartpa_param/tfa98xx*.{cnt,bin}`, `firmware/tfa98xx.cnt`, `smartpa_pm.txt` | **No.** Speaker protection for different amp + drivers; onn. uses aw882xx (`vendor/firmware/aw882xx_acf.bin`) |
| MTK AudioParam (ACF/DRC/SmartPa) | `etc/audio/audio_param/Playback{ACF,DRC}_AudioParam.xml` | **No.** MediaTek HAL format; onn. is Qualcomm |

Flattened speaker data (DAX units of 1/16 dB converted to dB; the 1/16 dB scale is the DAX tool convention, not verified against Dolby docs):
`work/donor-odm-audio/speaker_{music,FPS,MOBA}.csv` (20-band audio-optimizer gains + regulator thresholds) and `*.scalars.txt` (virtual bass, bass MBDRC, regulator, virtualizer settings).

## Caveats

- The audio-optimizer curve is a correction for the OnePlus Pad's 4-speaker enclosure (`oplus_spk_count=4`). On the onn.'s 2 speakers it is a different speaker's inverse response, not a tuning. The regulator thresholds are set for those drivers' excursion limits.
- `libswdap_sp.so` has `loadLicense`/`validateLicense` code paths. Whether it runs off-device is **UNKNOWN** (not tested).
- AGENTS.md rules keep the onn. odm. Any use of these files goes through an overlay/module, never by replacing the odm.

## Options (not done)

1. Run the Dolby DAP stack from a module overlay (libs + dmssp HAL + VINTF + SELinux + `audio_effects.xml` entries), with a **new `speaker` tuning for the onn.** (flat optimizer, conservative regulator) and keep only the speaker-independent profiles/IEQ/GEQ. Needs a device test of the license check first.
2. Use the onn.'s own DTS tuning (`/vendor/etc/dts`) which already matches the onn. speakers, if the model-string issue is accepted.
3. AOSP DynamicsProcessing EQ/limiter (see HANDOVER), tuned by measurement.
