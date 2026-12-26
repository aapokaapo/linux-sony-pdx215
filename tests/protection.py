# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched stereo ramp and fault shutdown against two simulated chips."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()

stub = r"""
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
typedef unsigned u32;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v,x) ((v) = (x))
#define time_after_eq(a,b) ((long)((a)-(b)) >= 0)
#define msecs_to_jiffies(ms) (ms)
#define DIV_ROUND_UP(n,d) (((n)+(d)-1)/(d))
#define DEFINE_MUTEX(n) int n
#define mutex_lock(p) assert(!(*(p))++)
#define mutex_unlock(p) assert((*(p))-- == 1)
#define dev_crit_ratelimited(...) ((void)0)
#define dev_err_ratelimited(...) ((void)0)
#define mod_delayed_work(q,w,d) ((w)->delay=(d))
#define cancel_delayed_work_sync(w) ((w)->delay=~0U)
#define schedule_delayed_work(w,d) ((w)->delay=(d))
#define to_delayed_work(w) (w)
#define container_of(w,t,f) ((t *)(w))
#define work_struct delayed_work
static unsigned long jiffies;
struct delayed_work { unsigned delay; };
struct regmap { unsigned gain, mask, ack, analog, power; bool off; };
struct cs_dsp { unsigned temp, exc, mute; };
static unsigned warnings;
#define dev_warn_ratelimited(...) ((void)warnings++)
static int cs35l41_pdx_read_status(struct cs_dsp *d, const char *name, unsigned id,
                                    unsigned offset, u32 *out)
{
    assert(id==0xcd && name && offset>=0x44 && offset<=0x46);
    *out = offset==0x44 ? d->temp : offset==0x45 ? d->exc : d->mute;
    return 0;
}
struct cs35l41_private {
    u32 pdx_exc_count;
    struct regmap *regmap;
    struct { bool fixed_firmware; struct cs_dsp cs_dsp; } dsp;
    struct delayed_work *pdx_urgent;
    bool pdx_requested, pdx_blocked, pdx_powered, pdx_output;
    unsigned pdx_applied, pdx_volume;
};
static struct regmap bus[2];
static struct regmap *dropped;
static int regmap_update_bits(struct regmap *b, unsigned reg, unsigned mask, unsigned val)
{
    assert(!bus[0].power && !bus[1].power);
    assert(reg==CS35L41_AMP_GAIN_CTRL && mask==0x3e0 && val==(18U<<5));
    if (b!=dropped) b->analog=val;
    return 0;
}
static int regmap_read_bypassed(struct regmap *b, unsigned reg, unsigned *out)
{
    if (reg==CS35L41_SP_ENABLES) *out=CS35L41_ASP_RX1_EN_MASK;
    else if (reg==CS35L41_AMP_GAIN_CTRL) *out=b->analog;
    else { assert(reg==CS35L41_PWR_CTRL2); *out=b->power; }
    return 0;
}
static int regmap_write(struct regmap *b, unsigned reg, unsigned val)
{
    if (reg==CS35L41_PWR_CTRL2) {
        assert(bus[0].analog==(18U<<5) && bus[1].analog==(18U<<5));
        b->power=val;
    } else if (reg==CS35L41_IRQ1_MASK1) b->mask=val;
    else if (reg==CS35L41_IRQ1_STATUS1) {
        assert(b->mask==~0U);
        b->ack=val;
    } else {
        assert(reg==CS35L41_AMP_DIG_VOL_CTRL);
        b->gain=val;
    }
    return 0;
}
static int cs35l41_pdx_stop(struct cs35l41_private *a)
{
    assert(bus[0].off && bus[1].off);
    a->pdx_powered=false;
    return 0;
}
static int cs35l41_pdx_quiet(struct regmap *b, unsigned r, unsigned mask, unsigned v, unsigned old)
{
    if (r==CS35L41_PWR_CTRL2) {
        assert(!v && old==CS35L41_AMP_EN_MASK);
        b->off=true;
    } else if (r==CS35L41_AMP_GAIN_CTRL) {
        assert(b->off && !v && old==(18U<<5) && (b->analog & mask)==old);
        b->analog=v;
    } else {
        assert(b->off && (b->gain & mask)==old);
        b->gain=v;
    }
    return 0;
}
#define cs35l41_pdx_cutoff(m) (-EIO)
#define cs35l41_pdx_renew(m) 0
#define cs35l41_pdx_verify(a) ((void)(a),0)
#define cs35l41_pdx_guard(a,b) 0
"""
exercise = r"""
int main(void)
{
    struct cs35l41_private chip={0};
    chip.dsp.cs_dsp.exc=1;
    assert(!cs35l41_pdx_check_limits(&chip));
    assert(!cs35l41_pdx_check_limits(&chip) && warnings==1 && !chip.pdx_blocked);
    chip.dsp.cs_dsp.exc=2;
    chip.dsp.cs_dsp.mute=1;
    assert(cs35l41_pdx_check_limits(&chip)==-EIO && warnings==2 && chip.pdx_blocked);
    chip.pdx_blocked=false;
    chip.dsp.cs_dsp.temp=1;
    chip.dsp.cs_dsp.mute=0;
    assert(cs35l41_pdx_check_limits(&chip)==-EIO && chip.pdx_blocked);
    for (int side=0;side<2;side++) {
        struct cs35l41_private a[2]={0};
        struct cs35l41_pdx_monitor m={.amps={a,a+1},.armed=true};
        for (int i=0;i<2;i++) {
            bus[i]=(struct regmap){0};
            a[i].pdx_requested=true;
            a[i].regmap=&bus[i];
            a[i].pdx_powered=a[i].dsp.fixed_firmware=true;
        }
        jiffies=~0UL-1000;
        dropped=&bus[side];
        assert(cs35l41_pdx_play(&m)==-EIO);
        assert(!bus[0].power && !bus[1].power);
        dropped=NULL;
        a[0].pdx_volume=1;
        assert(!cs35l41_pdx_play(&m));
        assert(cs35l41_pdx_volume(&m,44)==-EINVAL);
        assert(cs35l41_pdx_volume(&m,~0U)==-EINVAL);
        a[0].pdx_volume=43;
        assert(!cs35l41_pdx_start_watch(&m));
        for (unsigned step=0;step<768;step++) {
            unsigned before=bus[0].gain;
            assert(before==bus[1].gain);
            jiffies+=m.work.delay;
            cs35l41_pdx_watch(&m.work);
            unsigned next=before==0xbff8 ? 0x8000 : before+8;
            assert(!m.error && bus[0].gain==next && bus[1].gain==next);
        }
        assert(bus[0].gain==0x8000 && m.work.delay==100);
        assert(!cs35l41_pdx_volume(&m,1));
        unsigned low=bus[0].gain;
        assert(!cs35l41_pdx_volume(&m,20));
        assert(!cs35l41_pdx_volume(&m,15));
        assert(bus[0].gain==low && bus[1].gain==low);
        assert(!cs35l41_pdx_volume(&m,0));
        assert(bus[0].gain==CS35L41_PDX_MUTE && bus[1].gain==CS35L41_PDX_MUTE);
        assert(!cs35l41_pdx_volume(&m,43));
        assert(m.rise_left==368);
        assert(bus[0].gain==0xb180 && bus[1].gain==0xb180);
        m.xrun.delay=100;
        assert(cs35l41_pdx_latch_fault(a+side,CS35L41_TEMP_WARN));
        assert(bus[side].ack && !bus[1-side].mask && !m.work.delay);
        cs35l41_pdx_watch(&m.work);
        assert(m.error && !m.xrun.delay && !m.armed);
        assert(!a[0].pdx_powered && !a[1].pdx_powered);
        assert(!bus[0].analog && !bus[1].analog);
        cs35l41_pdx_disarm_irq(&m);
        cs35l41_pdx_trip(a+side);
        assert(m.work.delay==~0U);
    }
    puts("Stereo ramp, live retarget, mute, fault on either chip, paired stop and detach OK");
}
"""


def program(tree):
    directory = tree / "sound/soc/codecs"
    directory.mkdir(parents=True)
    for name in ("cs35l41.c", "cs35l41.h", "cs35l41-lib.c"):
        shutil.copyfile(src / "sound/soc/codecs" / name, directory / name)
    subprocess.run(["git", "apply", root / "patches/sound/cs35l41.patch"], cwd=tree, check=True)
    code = (directory / "cs35l41.c").read_text()

    def section(start, end):
        pos = code.index(start)
        return code[pos:code.index(end, pos)]

    body = (section("#define CS35L41_PDX_FAULTS", "static irqreturn_t cs35l41_irq")
            + section("#define CS35L41_PDX_UNITY", "static int cs35l41_stereo_get")
            + section("#define CS35L41_PDX_MUTE", "#define CS35L41_PDX_BOOST")
            + section("#define CS35L41_PDX_BOOST", "static int cs35l41_pdx_guard")
            + section("struct cs35l41_pdx_monitor {", "/* GPIO37")
            + section("static int cs35l41_pdx_quiesce", "/* Require an explicit")
            + section("static unsigned long cs35l41_pdx_next_step", "/*\n * STOP")
            + section("static int cs35l41_pdx_volume", "static void cs35l41_pdx_detach"))
    body += section("static int cs35l41_pdx_play(", "static int cs35l41_pdx_transition")
    code = (directory / "cs35l41.h").read_text()
    body = section("#define CS35L41_PDX_FEEDBACK", "#define CS35L41_PDX_MBOX_REPLY") + body
    body += section("static inline int cs35l41_pdx_check_limits", "/* Keep the DSP-owned mask")
    header = (src / "include/sound/cs35l41.h").read_text()
    macros = [line for line in header.splitlines() if line.startswith("#define CS35L41_")
              and line.split()[1] in stub + body + exercise]
    return "\n".join([*macros, stub, body, exercise])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "protection"
        subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Werror",
                        "-x", "c", "-", "-o", binary],
                       input=program(Path(tmp)), text=True, check=True)
        subprocess.run([binary], check=True)
