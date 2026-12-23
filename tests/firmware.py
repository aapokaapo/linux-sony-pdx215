# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched wm_adsp firmware lookup and preload callbacks without hardware."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()

stub = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define VISIBLE_IF_KUNIT
#define EXPORT_SYMBOL_IF_KUNIT(...)
#define EXPORT_SYMBOL_GPL(...)
#define KUNIT_STATIC_STUB_REDIRECT(...)
#define adsp_dbg(...)
#define adsp_err(...)
#define guard(x) (void)
#define kfree free
#define list_empty(p) true
#define WM_ADSP_NUM_FW 10
#define ADSP_MAX_STD_CTRL_SIZE 512
#define WMFW_CTL_FLAG_WRITEABLE 2
#define WMFW_CTL_FLAG_VOLATILE 4
#define SNDRV_CTL_ELEM_ACCESS_READ 1
#define SNDRV_CTL_ELEM_ACCESS_WRITE 2
#define SNDRV_CTL_ELEM_ACCESS_VOLATILE 4
#define SNDRV_CTL_ELEM_ACCESS_TLV_READ 16
#define SNDRV_CTL_ELEM_ACCESS_TLV_WRITE 32
#define SNDRV_CTL_ELEM_ACCESS_TLV_CALLBACK 64
#define kasprintf(gfp, ...) ({ char *p; asprintf(&p, __VA_ARGS__) < 0 ? NULL : p; })
struct firmware { int id; };
struct wm_adsp_fw_file { const struct firmware *firmware; char *filename; };
struct wm_adsp_fw_files { struct wm_adsp_fw_file wmfw, coeff; };
struct cs_dsp { bool booted; int pwr_lock; const char *name; void *dev; };
struct snd_soc_dapm_context { bool enabled; };
struct snd_soc_component { const char *name_prefix; struct snd_soc_dapm_context dapm; };
struct wm_adsp {
    struct cs_dsp cs_dsp;
    const char *system_name, *part, *fwf_name, *fwf_suffix;
    struct snd_soc_component *component;
    int fw, boot_work;
    bool wmfw_optional, bin_mandatory, fixed_firmware, preloaded, toggle_preload;
};
struct soc_mixer_control { int shift; };
struct soc_enum { int shift_l; };
struct snd_kcontrol { struct snd_soc_component *component; void *private_value; };
struct snd_ctl_elem_value {
    union { struct { unsigned item[1]; } enumerated; struct { long value[1]; } integer; } value;
};
static const struct { const char *file; } wm_adsp_fw[] = {[9] = {"spk-prot"}};
static const char *wm_adsp_fw_text[] = {[9] = "Protection"};
static struct snd_soc_component component = {.name_prefix = "L"};
static struct wm_adsp amp = {
    .component = &component, .cs_dsp.name = "DSP1", .part = "cs35l41",
    .system_name = "sony-pdx215", .fw = 9, .toggle_preload = true,
    .bin_mandatory = true, .fixed_firmware = true
};
#define snd_kcontrol_chip(k) ((k)->component)
#define snd_soc_component_get_drvdata(c) ((void)(c), &amp)
#define snd_soc_component_to_dapm(c) (&(c)->dapm)
#define snd_soc_dapm_force_enable_pin(d,p) ((d)->enabled = true)
#define snd_soc_dapm_disable_pin(d,p) ((d)->enabled = false)
#define snd_soc_dapm_sync(d) ((void)0)
static int present, requests, refs, boots, load_error;
static struct firmware token;
static int wm_adsp_firmware_request(const struct firmware **out, const char *name, void *dev)
{
    char path[128];
    requests++;
    bool bin = strstr(name, ".bin") != NULL;
    snprintf(path, sizeof(path), "cirrus/cs35l41-dsp1-spk-prot-sony-pdx215-%s.%s",
             !strcmp(component.name_prefix,"L") ? "l" : "r", bin ? "bin" : "wmfw");
    if (strcmp(path, name) == 0) {
        if (!(present & (bin ? 2 : 1)))
            return -ENOENT;
    } else {
        /* All fallback files exist. A fixed request must never reach them. */
        assert(!amp.fixed_firmware);
    }
    *out = &token;
    refs++;
    return 0;
}
static void release_firmware(const struct firmware *f)
{
    if (f) { assert(f == &token && refs); refs--; }
}
static int cs_dsp_power_up(struct cs_dsp *d, const struct firmware *fw, const char *fname,
                           const struct firmware *bin, const char *bname, const char *mode)
{
    assert(fw && bin && fname && bname && !strcmp(mode,"Protection"));
    boots++;
    d->booted = !load_error;
    return load_error;
}
static void flush_work(int *work);
"""

exercise = r"""
static void flush_work(int *work)
{
    assert(component.dapm.enabled);
    if (!amp.cs_dsp.booted)
        wm_adsp_power_up(&amp, true);
}
int main(void)
{
    for (unsigned flags=0;flags<8;flags++) {
        for (unsigned len=512;len<=513;len++) {
            bool large=len>512;
            unsigned rd=large ? 16|64 : 1, wr=large ? 32 : 2;
            unsigned vol=(!flags || (flags&4)) ? 4 : 0;
            unsigned write=(!flags || (flags&2)) ? wr : 0;
            assert(wmfw_convert_flags(flags,len,true)==(rd|vol));
            assert(wmfw_convert_flags(flags,len,false)==(rd|vol|write));
        }
    }
    puts("WM ADSP: fixed byte and TLV controls read-only, legacy flags unchanged");
    struct soc_mixer_control mc = {1};
    struct soc_enum sel = {0};
    struct snd_kcontrol k = {&component, &mc}, fw = {&component, &sel};
    struct snd_ctl_elem_value v = {0};
    assert(wm_adsp_fw_put(&fw,&v) == -EPERM && amp.fw == 9);
    v.value.enumerated.item[0] = 9;
    assert(wm_adsp_fw_put(&fw,&v) == 0);
    for (int i=0; i<2; i++) {
        component.name_prefix = i ? "R" : "L";
        for (present=0; present<4; present++) {
            requests = boots = 0;
            v.value.integer.value[0] = 1;
            int ret = wm_adsp2_preloader_put(&k,&v);
            assert(requests == (present & 1 ? 2 : 1) && refs == 0);
            assert(!component.dapm.enabled);
            if (present != 3) {
                assert(ret == -EIO && !amp.preloaded && !boots);
                continue;
            }
            assert(ret == 1 && amp.preloaded && boots == 1);
            assert(!wm_adsp2_preloader_put(&k,&v) && boots == 1);
            v.value.integer.value[0] = 0;
            assert(wm_adsp2_preloader_put(&k,&v) == 1 && !amp.preloaded);
            amp.cs_dsp.booted = false;
        }
    }
    present = 3;
    load_error = -EINVAL;
    v.value.integer.value[0] = 1;
    assert(wm_adsp2_preloader_put(&k,&v) == -EIO && !amp.preloaded && !refs);
    load_error = 0;
    component.name_prefix = NULL;
    assert(wm_adsp_power_up(&amp,true) == -EINVAL);
    component.name_prefix = "L";
    amp.system_name = NULL;
    assert(wm_adsp_power_up(&amp,true) == -EINVAL);
    amp.fixed_firmware = false;
    assert(!wm_adsp_power_up(&amp,true) && !refs);
    puts("WM ADSP: strict L/R pairs, failure recovery and legacy lookup OK");
}
"""

with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp)
    directory = tree / "sound/soc/codecs"
    directory.mkdir(parents=True)
    for name in ("wm_adsp.h", "wm_adsp.c"):
        shutil.copyfile(src / "sound/soc/codecs" / name, directory / name)
    subprocess.run(["git", "apply", root / "patches/sound/wm-adsp.patch"], cwd=tree, check=True)
    code = (directory / "wm_adsp.c").read_text()

    def section(start, end):
        pos = code.index(start)
        return code[pos:code.index(end, pos)]

    callbacks = [
        section("static unsigned int wmfw_convert_flags(", "static void wm_adsp_ctl_work("),
        section("int wm_adsp_fw_put(", "EXPORT_SYMBOL_GPL(wm_adsp_fw_put)"),
        section("VISIBLE_IF_KUNIT void wm_adsp_release_firmware_files(",
                "VISIBLE_IF_KUNIT int wm_adsp_firmware_request("),
        section("static int wm_adsp_request_firmware_file(",
                "EXPORT_SYMBOL_IF_KUNIT(wm_adsp_request_firmware_files)"),
        section("int wm_adsp2_preloader_put(", "EXPORT_SYMBOL_GPL(wm_adsp_power_up)"),
    ]
    binary = tree / "firmware"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-x", "c", "-", "-o", binary],
                   input="\n".join([stub, *callbacks, exercise]), text=True, check=True)
    subprocess.run([binary], check=True)
