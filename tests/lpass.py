# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched LPASS TX mixer callbacks with an in-memory ASoC stub."""
import os
from pathlib import Path
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
source = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()
codec = source / "sound/soc/codecs/lpass-tx-macro.c"
patch = root / "patches/sound/lpass-tx.patch"

stub = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
typedef unsigned int u32;
enum { TX_MACRO_AIF1_CAP, TX_MACRO_AIF2_CAP, TX_MACRO_AIF3_CAP };
#define TX_MACRO_DEC_MAX 8
struct tx_macro { unsigned long active_ch_mask[3]; };
struct snd_soc_component { struct tx_macro tx; };
struct snd_soc_dai { struct snd_soc_component *component; unsigned id; };
struct snd_soc_dapm_widget { struct snd_soc_component *dapm; unsigned shift; };
struct soc_mixer_control { unsigned shift; };
struct snd_kcontrol { struct snd_soc_dapm_widget *widget; void *private_value; };
struct snd_ctl_elem_value { struct { struct { long value[1]; } integer; } value; };
#define snd_soc_dapm_kcontrol_to_widget(k) ((k)->widget)
#define snd_soc_dapm_to_component(d) (d)
#define snd_soc_component_get_drvdata(c) (&(c)->tx)
#define READ_ONCE(x) (x)
#define hweight32(x) __builtin_popcount(x)
#define test_bit(n, p) (!!(*(p) & (1UL << (n))))
#define for_each_set_bit(n, p, count) for (n=0; n<count; n++) if (test_bit(n, p))
#define CDC_TXn_TX_PATH_CTL(n) (n)
#define CDC_TXn_PGA_MUTE_MASK 0x10
static bool test_and_set_bit(unsigned n, unsigned long *p) {
    bool old = test_bit(n, p);
    *p |= 1UL << n;
    return old;
}
static bool test_and_clear_bit(unsigned n, unsigned long *p) {
    bool old = test_bit(n, p);
    *p &= ~(1UL << n);
    return old;
}
static unsigned updates, touched, muted;
#define snd_soc_dapm_mixer_update_power(d,k,v,u) (assert(!(u)), updates++)
static void snd_soc_component_write_field(struct snd_soc_component *c,
                                          unsigned n, unsigned mask, int value) {
    assert(n < 8 && !(touched & (1U << n)) && mask == CDC_TXn_PGA_MUTE_MASK);
    touched |= 1U << n;
    if (value) muted |= 1U << n;
}
"""

exercise = r"""
int main(void) {
    for (unsigned id = 0; id < 3; id++)
    for (unsigned mask = 0; mask < 256; mask++)
    for (unsigned bit = 0; bit < 8; bit++)
    for (unsigned on = 0; on <= 1; on++) {
        struct snd_soc_component c = { .tx.active_ch_mask = {0x5a,0x33,0x96} };
        struct snd_soc_dai dai = { &c, id };
        struct snd_soc_dapm_widget w = { &c, id };
        struct soc_mixer_control mc = { bit };
        struct snd_kcontrol k = { &w, &mc };
        struct snd_ctl_elem_value value = {0};
        c.tx.active_ch_mask[id] = mask;
        struct tx_macro want = c.tx;
        unsigned result = on ? mask | (1U << bit) : mask & ~(1U << bit);
        want.active_ch_mask[id] = result;
        updates = 0;
        value.value.integer.value[0] = on;
        assert(tx_macro_tx_mixer_put(&k, &value) == (result != mask));
        assert(tx_macro_tx_mixer_put(&k, &value) == 0);
        assert(updates == (result != mask));
        value.value.integer.value[0] = !on;
        assert(tx_macro_tx_mixer_get(&k, &value) == 0);
        assert(value.value.integer.value[0] == on);
        for (unsigned i = 0; i < 3; i++)
            assert(c.tx.active_ch_mask[i] == want.active_ch_mask[i]);
        unsigned count = 99, slots = 999;
        assert(tx_macro_get_channel_map(&dai, &count, &slots, NULL, NULL) == 0);
        assert(count == __builtin_popcount(result) && slots == result);
        for (int mute = 0; mute <= 1; mute++) {
            muted = touched = 0;
            assert(tx_macro_digital_mute(&dai, mute, 1) == 0);
            assert(touched == result && muted == (mute ? result : 0));
        }
    }
    puts("LPASS TX: 12288 channel transitions, repeated writes and mute OK");
}
"""

with tempfile.TemporaryDirectory() as tmp:
    # Apply to stdout so the pinned checkout stays clean.
    code = subprocess.check_output(
        ["patch", "--silent", "--fuzz=0", "-o", "-", codec, patch], cwd=tmp, text=True)
    callbacks = []
    for name in ("tx_mixer_get", "tx_mixer_put", "get_channel_map", "digital_mute"):
        start = code.index("static int tx_macro_" + name + "(")
        callbacks.append(code[start:code.index("\n}", start) + 2])
    binary = Path(tmp) / "lpass"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-x", "c", "-", "-o", binary],
                   input="\n".join([stub, *callbacks, exercise]), text=True, check=True)
    subprocess.run([binary], check=True)
