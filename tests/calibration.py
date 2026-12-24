# SPDX-License-Identifier: GPL-2.0-only
"""Run PDX215 calibration through the pinned Cirrus XM transfer and startup code in RAM."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()

stub = r"""
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
typedef uint32_t u32, __be32;
#undef static_assert
#define static_assert(expr) _Static_assert(expr, #expr)
#define U16_MAX UINT16_MAX
#define be32_to_cpu be32toh
#define cpu_to_be32 htobe32
#define WARN(...) assert(0)
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define sizeof_field(t,f) sizeof(((t *)0)->f)
#define container_of(p,t,f) ((t *)(p))
#define SNDRV_CTL_ELEM_TYPE_BYTES 1
#define SNDRV_CTL_ELEM_IFACE_MIXER 2
#define SNDRV_CTL_ELEM_ACCESS_WRITE 4
#define SNDRV_CTL_ELEM_ACCESS_VOLATILE 8
#define cs_dsp_err(...) ((void)0)
static void mutex_lock(int *lock) { assert(!*lock); *lock = 1; }
static void mutex_unlock(int *lock) { assert(*lock); *lock = 0; }
static int *acquire(int *lock) { mutex_lock(lock); return lock; }
static void release(int **lock) { mutex_unlock(*lock); }
#define guard(type) int *held __attribute__((cleanup(release))) = acquire
#define lockdep_assert_held(p) assert(*(p))
#define list_for_each_entry(p,h,field) for ((p)=*(h); (p); (p)=(p)->next)
struct cs_dsp;
struct cs_dsp_coeff_ctl {
    struct cs_dsp *dsp;
    struct cs_dsp_coeff_ctl *next;
    const char *fw_name, *subname;
    unsigned subname_len, offset, flags, type, len;
    struct { unsigned alg; int type; unsigned base; } alg_region;
    bool enabled, set;
    unsigned char cache[4];
};
struct cs_dsp_region { int type; unsigned base; };
struct ops {
    unsigned (*region_to_reg)(const struct cs_dsp_region *, unsigned);
    int (*pre_run)(struct cs_dsp *), (*post_run)(struct cs_dsp *);
    int (*enable_core)(struct cs_dsp *), (*start_core)(struct cs_dsp *);
    int (*lock_memory)(struct cs_dsp *, unsigned);
    void (*stop_core)(struct cs_dsp *), (*disable_core)(struct cs_dsp *);
};
struct cs_dsp {
    struct cs_dsp_region mem[1];
    int num_mems;
    struct cs_dsp *regmap;
    int pwr_lock;
    bool booted, running, hibernating;
    unsigned fw_id, fw_id_version, lock_regions;
    const char *fw_name;
    struct cs_dsp_coeff_ctl *ctl_list;
    struct ops *ops, *client_ops;
};
struct wm_adsp {
    struct cs_dsp cs_dsp;
    int (*pre_run)(struct wm_adsp *);
    bool fixed_firmware, preloaded, fatal_error;
};
struct cs35l41_private {
    struct wm_adsp dsp;
    bool pdx_blocked, pdx_requested;
    unsigned pdx_volume;
    struct { int bst_type; } hw_cfg;
    __be32 calibration[3];
    int dsp_owner;
    struct cs_dsp *regmap;
};
struct snd_soc_dapm_widget {
    const char *name;
    int id, reg, shift, mask, on_val, off_val, num_kcontrols, event_flags;
    void *kcontrol_news;
    void (*event)(void);
};
struct snd_soc_dapm_context {
    bool disconnected, registered;
    const struct snd_soc_dapm_widget *amp;
};
struct snd_soc_component {
    struct cs35l41_private amp;
    struct snd_soc_dapm_context pins;
    const char *name_prefix;
    struct fake_card { int snd_card; } *card;
};
struct snd_kcontrol { struct snd_soc_component component; };
struct snd_ctl_elem_value { union { struct { unsigned char data[12]; } bytes;
    struct { long value[1]; } integer; } value; };
#define WRITE_ONCE(x,v) ((x)=(v))
#define SOC_SINGLE_BOOL_EXT(text,unused,read,write) {.name=text,.get=read,.put=write}
#define DECLARE_TLV_DB_SCALE(name,base,step,mute) int name[] = {base,step,mute}
#define SOC_SINGLE_EXT_TLV(text,reg,shift,max,invert,read,write,scale) \
    {.name=text,.get=read,.put=write,.tlv=scale,.limit=max}
struct snd_ctl_elem_info { unsigned type, count; };
struct snd_kcontrol_new {
    unsigned iface, access, limit;
    const int *tlv;
    const char *name;
    int (*info)(struct snd_kcontrol *, struct snd_ctl_elem_info *);
    int (*put)(struct snd_kcontrol *, struct snd_ctl_elem_value *);
    int (*get)(struct snd_kcontrol *, struct snd_ctl_elem_value *);
};
#define snd_kcontrol_chip(k) (&(k)->component)
#define snd_soc_component_get_drvdata(c) (&(c)->amp)
#define snd_soc_component_to_dapm(c) (&(c)->pins)
#define CS35L41_EXT_BOOST 1
#define CS35L41_PWR_CTRL2 0x2018
#define SND_SOC_NOPM (-1)
enum { snd_soc_dapm_out_drv, SND_SOC_DAPM_PRE_PMU=1, SND_SOC_DAPM_POST_PMD=2 };
static void cs35l41_main_amp_event(void) {}
static const struct snd_soc_dapm_widget cs35l41_ext_bst_widget[1];
static int widget_error;
static int snd_soc_dapm_new_controls(struct snd_soc_dapm_context *pins,
                                     const struct snd_soc_dapm_widget *w, int n)
{
    assert(n==1 && !strcmp(w->name, "Main AMP"));
    if (widget_error) return widget_error;
    pins->amp=w;
    return 0;
}
#define snd_soc_dapm_add_routes(...) (-EINVAL)
#define wm_adsp2_component_probe(...) 0
static int pin_error;
static int snd_soc_dapm_disable_pin(struct snd_soc_dapm_context *pins, const char *pin)
{
    assert(!strcmp(pin, "SPK"));
    pins->disconnected = !pin_error;
    return pin_error;
}
#define snd_ctl_new1(control,component) (control)
static unsigned stereo_controls;
static int snd_ctl_add(int card, const struct snd_kcontrol_new *ctl)
{
    assert(!strcmp(ctl->name, "Protected Speaker Playback Volume"));
    assert(ctl->limit == 43 && ctl->tlv[0] == -8600 && ctl->tlv[1] == 200 && ctl->tlv[2]);
    stereo_controls++;
    return 0;
}
static int snd_soc_add_component_controls(struct snd_soc_component *c,
                                          const struct snd_kcontrol_new *ctl, int n)
{
    assert(n == 1 && c->pins.disconnected);
    if (!strcmp(ctl->name,"Protected Speaker Switch")) return 0;
    assert(!strcmp(ctl->name, "DSP1 Calibration"));
    c->pins.registered = true;
    return 0;
}
static int wm_adsp_control_add(struct cs_dsp_coeff_ctl *ctl) { return 77; }
static int fail, corrupt, transfers, started;
static unsigned char bus[10][4];
static int cs_dsp_coeff_write_ctrl_raw(struct cs_dsp_coeff_ctl *c, unsigned off,
                                       const void *buf, size_t len)
{
    assert(0 && "sync must never overwrite verified XM");
    return -EINVAL;
}
static int access_word(struct cs_dsp *d, unsigned reg, size_t len)
{
    static const unsigned expected[] = {0x2800268,0x2800270,0x2800274};
    assert(d->pwr_lock && !d->running && !started && len == 4);
    assert(transfers < 6 && reg == expected[transfers % 3]);
    if (++transfers == fail)
        return -EREMOTEIO;
    return (reg - 0x2800250) / 4;
}
static int regmap_raw_write(struct cs_dsp *d, unsigned reg, const void *buf, size_t len)
{
    assert(transfers < 3);
    int index = access_word(d,reg,len);
    if (index < 0)
        return index;
    memcpy(bus[index],buf,len);
    if (transfers == 3 && corrupt)
        bus[corrupt][3] ^= 1;
    return 0;
}
static int regmap_raw_read(struct cs_dsp *d, unsigned reg, void *buf, size_t len)
{
    if (d->running) {
        extern int halo;
        assert(d->pwr_lock && reg == 0x2800040 && len == 4);
        if (halo < 0) return halo;
        __be32 word = htobe32(halo);
        memcpy(buf,&word,len);
        return 0;
    }
    assert(transfers >= 3);
    int index = access_word(d,reg,len);
    if (index < 0)
        return index;
    memcpy(buf,bus[index],len);
    return 0;
}
static int start(struct cs_dsp *dsp)
{
    assert(dsp->pwr_lock && transfers == 6 && !started);
    started++;
    return 0;
}
"""

playback = r"""
struct snd_soc_dai { struct snd_soc_component *component; };
struct snd_pcm_substream { int stream; };
struct snd_pcm_hw_params { int error; };
#define SNDRV_PCM_STREAM_PLAYBACK 0
#define CS35L41_PWR_CTRL1 0x2014
#define CS35L41_DSP_MBOX_2 0x13004
#define CS35L41_AMP_EN_MASK 1
#define atomic_read(p) (*(p))
#define READ_ONCE(v) (v)
#define atomic_set_release(p,v) (*(p)=(v))
static int atomic_cmpxchg(int *p, int old, int value)
{
    int prior = *p;
    if (prior == old) *p = value;
    return prior;
}
#define read_poll_timeout(fn,err,cond,us,max,first,...) \
    ({ (err) = fn(__VA_ARGS__); (cond) ? 0 : -ETIMEDOUT; })
int halo = 2;
static int mailbox = CSPL_MBOX_STS_RUNNING, power, output, load_error, stops, downs;
static int regmap_read(struct cs_dsp *d, unsigned reg, unsigned *val)
{
    assert(d->running && reg == CS35L41_DSP_MBOX_2);
    *val = mailbox;
    return mailbox < 0 ? mailbox : 0;
}
static int regmap_read_bypassed(struct cs_dsp *d, unsigned reg, unsigned *val)
{
    assert(d->running && (reg == CS35L41_PWR_CTRL1 || reg == CS35L41_PWR_CTRL2));
    int result = reg == CS35L41_PWR_CTRL1 ? power : output;
    *val = result;
    return result < 0 ? result : 0;
}
typedef int snd_kcontrol_put_t(struct snd_kcontrol *, struct snd_ctl_elem_value *);
#define snd_soc_dapm_kcontrol_to_component(k) (&(k)->component)
#define snd_soc_put_volsw_sx wm_adsp2_preloader_put
#define snd_soc_put_volsw wm_adsp2_preloader_put
#define snd_soc_put_enum_double wm_adsp2_preloader_put
#define snd_soc_dapm_put_enum_double wm_adsp2_preloader_put
static int writes;
static int wm_adsp2_preloader_put(struct snd_kcontrol *k, struct snd_ctl_elem_value *v)
{
    writes++;
    assert(k->component.amp.dsp_owner == 1 || !k->component.amp.dsp.fixed_firmware);
    return load_error ?: 1;
}
static int cs35l41_pcm_hw_params(struct snd_pcm_substream *s, struct snd_pcm_hw_params *p,
                                 struct snd_soc_dai *dai) { return p->error; }
static int wm_adsp_power_up(struct wm_adsp *wm, bool load)
{
    assert(load && !wm->cs_dsp.booted && !wm->cs_dsp.running);
    wm->cs_dsp.booted = !load_error;
    transfers=started=0;
    return load_error;
}
static int wm_adsp_run(struct wm_adsp *wm) { return cs_dsp_run(&wm->cs_dsp); }
static void wm_adsp_stop(struct wm_adsp *wm)
{
    assert(wm->cs_dsp.booted && wm->cs_dsp.running);
    wm->cs_dsp.running = false;
    stops++;
}
static void wm_adsp_power_down(struct wm_adsp *wm)
{
    assert(wm->cs_dsp.booted && !wm->cs_dsp.running);
    wm->cs_dsp.booted = false;
    downs++;
}
"""

exercise = r"""
static struct snd_ctl_elem_value record(u32 resistance, u32 status, u32 checksum)
{
    struct snd_ctl_elem_value result;
    __be32 words[] = { htobe32(resistance), htobe32(status), htobe32(checksum) };
    memcpy(result.value.bytes.data, words, sizeof(words));
    return result;
}

int main(void)
{
    struct snd_kcontrol channels[2] = {0};
    struct cs_dsp_coeff_ctl controls[2][4] = {0};
    struct snd_soc_dai dais[2];
    struct snd_pcm_substream pcm = {0}, capture = {1};
    struct snd_pcm_hw_params params = {0};
    struct ops ops = {.region_to_reg=cs_dsp_halo_region_to_reg, .pre_run = wm_adsp_pre_run, .start_core = start};
    struct snd_ctl_elem_info info;
    const struct snd_kcontrol_new *cal = &cs35l41_cal_control;
    const struct snd_kcontrol_new *sw = &cs35l41_speaker_control;
    struct snd_ctl_elem_value request={0};
    assert(!sw->get(channels,&request) && !request.value.integer.value[0]);
    request.value.integer.value[0]=2;
    assert(sw->put(channels,&request)==-EINVAL);
    request.value.integer.value[0]=1;
    channels->component.amp.dsp_owner=CS35L41_DSP_PLAYBACK;
    assert(sw->put(channels,&request)==-EBUSY);
    channels->component.amp.dsp_owner=CS35L41_DSP_IDLE;
    assert(sw->put(channels,&request)==1 && !sw->put(channels,&request));
    channels->component.amp.pdx_blocked=true;
    assert(sw->put(channels,&request)==-EIO);
    request.value.integer.value[0]=0;
    assert(sw->put(channels,&request)==1 && !channels->component.amp.pdx_requested);
    channels->component.amp.pdx_blocked=false;
    assert(cal->access == (SNDRV_CTL_ELEM_ACCESS_WRITE | SNDRV_CTL_ELEM_ACCESS_VOLATILE));
    assert(!cal->info(channels, &info) && info.count == 12 && info.type == SNDRV_CTL_ELEM_TYPE_BYTES);
    const char *names[] = {"CAL_R","CAL_STATUS","CAL_CHECKSUM"};
    unsigned offsets[] = {6,8,9};
    struct snd_ctl_elem_value good[] = {record(0x1234,1,0x1235), record(0xffff,1,0x10000)};
    for (int side=0; side<2; side++) {
        struct snd_kcontrol *k = &channels[side];
        struct fake_card card = {0};
        k->component.card = &card;
        k->component.name_prefix = side ? "R" : "L";
        struct wm_adsp *wm = &k->component.amp.dsp;
        struct cs_dsp *d = &wm->cs_dsp;
        struct cs_dsp_coeff_ctl *c = controls[side];
        assert(!cs35l41_component_probe(&k->component));
        assert(!k->component.pins.disconnected && !k->component.pins.registered);
        const struct snd_soc_dapm_widget *w = k->component.pins.amp;
        assert(w->reg == CS35L41_PWR_CTRL2 && !w->shift && w->mask == 1);
        assert(w->event == cs35l41_main_amp_event);
        assert(w->event_flags == (SND_SOC_DAPM_PRE_PMU | SND_SOC_DAPM_POST_PMD));
        wm->fixed_firmware = true;
        k->component.pins.amp = NULL;
        widget_error = -ENOMEM;
        assert(cs35l41_component_probe(&k->component) == -ENOMEM);
        assert(!k->component.pins.amp && !k->component.pins.registered);
        widget_error = 0;
        pin_error = -ENODEV;
        assert(cs35l41_component_probe(&k->component) == -ENODEV);
        assert(!k->component.pins.registered);
        pin_error = 0;
        assert(!cs35l41_component_probe(&k->component) && k->component.pins.registered);
        assert(stereo_controls == 1);
        if (!side) {
            const struct snd_kcontrol_new *level = &cs35l41_stereo_control;
            assert(!level->get(k,&request) && request.value.integer.value[0] == 20);
            k->component.amp.dsp_owner = CS35L41_DSP_PLAYBACK;
            for (int v=-1;v<=44;v++) {
                request.value.integer.value[0] = v;
                if (v<0 || v>43) {
                    assert(level->put(k,&request)==-EINVAL);
                    continue;
                }
                assert(level->put(k,&request)==1 && level->put(k,&request)==0);
                assert(!level->get(k,&request) && request.value.integer.value[0]==v);
            }
            k->component.amp.pdx_blocked = true;
            request.value.integer.value[0] = 10;
            assert(level->put(k,&request)==-EIO);
            request.value.integer.value[0] = 0;
            assert(level->put(k,&request)==1);
            k->component.amp.pdx_blocked = false;
            k->component.amp.dsp_owner = CS35L41_DSP_IDLE;
        }
        w = k->component.pins.amp;
        assert(w->reg == SND_SOC_NOPM && !w->event && !w->event_flags);
        wm->pre_run = cs35l41_cal_pre_run;
        *d = (struct cs_dsp){.fw_name="Protection", .fw_id=0x400a4, .fw_id_version=0x1b00,
                             .num_mems=1, .mem={{WMFW_ADSP2_XM,0x2800000}}, .regmap=d,
                             .ctl_list=c, .ops=&ops, .client_ops=&ops};
        for (int i=0; i<3; i++) {
            c[i] = (struct cs_dsp_coeff_ctl){.dsp=d, .next=i==2 ? NULL : c+i+1,
                     .fw_name=d->fw_name, .subname=names[i], .subname_len=strlen(names[i]),
                     .offset=offsets[i], .type=4, .len=4, .enabled=true, .alg_region={205,5,0x94}};
            assert(!cs35l41_cal_control_add(wm,&c[i]));
        }
        struct cs_dsp_coeff_ctl other = c[0];
        other.subname = "CAL_R_SELECTED";
        assert(cs35l41_cal_control_add(wm,&other) == 77);
        assert(cal->put(k,&good[side]) == -EAGAIN);
        d->booted = true;
        assert(cs_dsp_run(d) == -ENODATA && !transfers && !started);
        d->hibernating = true;
        assert(cal->put(k,&good[side]) == -EBUSY);
        d->hibernating = false;
        assert(cal->put(k,&good[side]) == 1 && transfers == 6);
        transfers = 0;
        struct snd_ctl_elem_value bad[] = {record(0,1,1),record(0x10000,1,0x10001),
            record(1,0,2),record(1,1,1),record(1,0x1000000,2),record(UINT32_MAX,1,0)};
        for (int i=0; i<ARRAY_SIZE(bad); i++)
            assert(cal->put(k,&bad[i]) == -EINVAL);
        assert(!transfers);
        memset(bus,0,sizeof(bus));
        assert(!cal->put(k,&good[side]) && transfers == 6);
        for (int i=0; i<3; i++)
            assert(!memcmp(bus[offsets[i]], good[side].value.bytes.data + 4*i, 4));
        transfers = 0;
#define INVALID(field, value, error) do { \
    __auto_type saved = (field); (field) = (value); \
    assert(cal->put(k,&good[side]) == -(error)); \
    assert(cs_dsp_run(d) == -(error) && !d->running && !started && !transfers); \
    (field) = saved; \
} while (0)
        INVALID(d->fw_id,0,EINVAL);
        INVALID(d->fw_id_version,0,EINVAL);
        INVALID(c[0].subname_len,3,EINVAL);
        for (int i=0; i<3; i++) {
            INVALID(c[i].enabled,false,ENOENT);
            INVALID(c[i].len,3,EINVAL);
            INVALID(c[i].offset,7,EINVAL);
            INVALID(c[i].flags,4,EINVAL);
            INVALID(c[i].alg_region.base,UINT32_MAX,EINVAL);
            INVALID(c[i].set,true,EINVAL);
            INVALID(c[i].type,0,EINVAL);
            INVALID(c[i].alg_region.type,6,ENOENT);
            INVALID(c[i].alg_region.alg,206,ENOENT);
            INVALID(c[i].subname,"OTHER",ENOENT);
        }
    }
    for (int side=0; side<2; side++) {
        struct snd_kcontrol *k = &channels[side];
        struct fake_card card = {0};
        k->component.card = &card;
        k->component.name_prefix = side ? "R" : "L";
        struct cs_dsp *d = &k->component.amp.dsp.cs_dsp;
        for (int f=1; f<=6; f++) {
            fail=f;
            transfers=0;
            assert(cal->put(k,&good[!side]) == -EREMOTEIO && transfers == fail);
            assert(!memcmp(k->component.amp.calibration,good[side].value.bytes.data,12));
            transfers=0;
            assert(cs_dsp_run(d) == -EREMOTEIO && transfers == fail && !started && !d->running);
        }
        fail=0;
        for (int i=0; i<3; i++) {
            corrupt=offsets[i];
            transfers=0;
            assert(cal->put(k,&good[!side]) == -EIO && transfers == 4+i);
            assert(!memcmp(k->component.amp.calibration,good[side].value.bytes.data,12));
            transfers=0;
            assert(cs_dsp_run(d) == -EIO && transfers == 4+i && !started && !d->running);
        }
        transfers=corrupt=0;
        memset(bus,0,sizeof(bus));
        assert(!cs_dsp_run(d) && started == 1 && d->running);
        for (int i=0; i<3; i++)
            assert(!memcmp(bus[offsets[i]], good[side].value.bytes.data + 4*i, 4));
        assert(cal->put(k,&good[!side]) == -EBUSY && transfers == 6 && !d->pwr_lock);
        started=0;
        d->running=d->booted=false;
        dais[side].component=&k->component;
        k->component.amp.regmap=d;
        struct cs_dsp_coeff_ctl *c=controls[side];
        c[2].next=c+3;
        c[3]=(struct cs_dsp_coeff_ctl){.dsp=d,.fw_name=d->fw_name,.subname="HALO_STATE",
                 .subname_len=10,.len=4,.enabled=true,.alg_region={0x400a4,5,0x10}};
    }
    puts("CS35L41: L/R XM readback, 24 transfer errors, 12 mismatches and retries OK");
    struct cs35l41_private *r=&channels[1].component.amp;
    struct snd_soc_dai *right=dais+1;
    snd_kcontrol_put_t *puts_guarded[] = {
        cs35l41_preload_put, cs35l41_volume_put, cs35l41_mixer_put,
        cs35l41_ramp_put, cs35l41_route_put,
    };
    for (unsigned j=0;j<ARRAY_SIZE(puts_guarded);j++) {
        snd_kcontrol_put_t *write=puts_guarded[j];
        writes=0;
        r->dsp.fixed_firmware=true;
        r->dsp_owner=CS35L41_DSP_PLAYBACK;
        assert(write(channels+1,NULL)==-EBUSY && !writes && r->dsp_owner==CS35L41_DSP_PLAYBACK);
        r->dsp_owner=CS35L41_DSP_CONTROL;
        assert(write(channels+1,NULL)==-EBUSY && !writes && r->dsp_owner==CS35L41_DSP_CONTROL);
        r->dsp_owner=0;
        r->pdx_blocked=true;
        assert(write(channels+1,NULL)==-EIO && !writes && !r->dsp_owner);
        r->pdx_blocked=false;
        load_error=-EREMOTEIO;
        assert(write(channels+1,NULL)==-EREMOTEIO && writes==1 && !r->dsp_owner);
        load_error=0;
        assert(write(channels+1,NULL)==1 && writes==2 && !r->dsp_owner);
        r->dsp.fixed_firmware=false;
        r->dsp_owner=CS35L41_DSP_PLAYBACK;
        assert(write(channels+1,NULL)==1 && writes==3 && r->dsp_owner==CS35L41_DSP_PLAYBACK);
        r->dsp_owner=0;
    }
    puts("CS35L41: control exclusion, failed writes and generic codec passthrough OK");
    r->dsp.fixed_firmware=false;
    assert(!cs35l41_hw_params(&pcm,&params,right) && !r->dsp_owner);
    assert(cs35l41_preload_put(channels+1,NULL)==1);
    r->dsp.fixed_firmware=true;
    r->pdx_blocked=true;
    assert(cs35l41_hw_params(&pcm,&params,right)==-EIO && !r->dsp_owner);
    assert(cs35l41_preload_put(channels+1,NULL)==-EIO && !r->dsp_owner);
    r->pdx_blocked=false;
    assert(!cs35l41_hw_params(&capture,&params,right) && !r->dsp_owner);
    r->dsp_owner=CS35L41_DSP_CONTROL;
    assert(cs35l41_hw_params(&pcm,&params,right)==-EBUSY);
    assert(!cs35l41_hw_free(&pcm,right) && r->dsp_owner==CS35L41_DSP_CONTROL);
    r->dsp_owner=0;
    r->dsp.preloaded=true;
    assert(cs35l41_hw_params(&pcm,&params,right)==-EBUSY && !r->dsp_owner);
    r->dsp.preloaded=false;
    int errors[]={-EINVAL,-ENOENT,-EREMOTEIO,-ETIMEDOUT,-EIO,-EINVAL,-EIO,
                  -EREMOTEIO,-EBUSY,-ENXIO,-EBUSY,-EIO,-EIO,0,0};
    for (int i=0; i<ARRAY_SIZE(errors); i++) {
        assert(!cs35l41_hw_params(&pcm,&params,dais));
        assert(cs35l41_preload_put(channels,NULL)==-EBUSY);
        assert(!cs35l41_hw_free(&capture,dais) && channels[0].component.amp.dsp.cs_dsp.running);
        params.error=i==0 ? -EINVAL : 0;
        load_error=i==1 ? -ENOENT : 0;
        fail=i==2 ? 3 : 0;
        halo=i==3 ? 1 : i==4 ? -EIO : 2;
        controls[1][3].enabled=i!=5;
        mailbox=i==6 ? CSPL_MBOX_STS_RDY_FOR_REINIT : i==7 ? -EREMOTEIO :
                i==14 ? CSPL_MBOX_STS_PAUSED : CSPL_MBOX_STS_RUNNING;
        power=i==8 ? 1 : i==9 ? -ENXIO : 0;
        output=i==10 ? 1 : i==11 ? -EIO : 0;
        r->dsp.fatal_error=i==12;
        int before=stops, unloaded=downs;
        assert(cs35l41_hw_params(&pcm,&params,right)==errors[i]);
        assert(r->dsp.cs_dsp.running==!errors[i] && r->dsp.cs_dsp.booted==!errors[i]);
        assert((r->dsp_owner == 0) == (errors[i] != 0));
        if (!errors[i]) assert(cs35l41_hw_params(&pcm,&params,right)==-EBUSY);
        assert(!cs35l41_hw_free(&pcm,right) && !cs35l41_hw_free(&pcm,right));
        assert(stops==before+(i>=3) && downs==unloaded+(i>=2));
        assert(!cs35l41_hw_free(&pcm,dais) && !channels[0].component.amp.dsp_owner);
        assert(stops==before+(i>=3)+1 && downs==unloaded+(i>=2)+1);
        assert(cs35l41_preload_put(channels+1,NULL)==(load_error ?: 1) && !r->dsp_owner);
        params.error=load_error=fail=power=output=r->dsp.fatal_error=0;
        halo=2;
        mailbox=CSPL_MBOX_STS_RUNNING;
    }
    puts("CS35L41: stereo startup, 13 peer failures, preload exclusion and teardown OK");
}
"""

def function(text, name):
    pos = text.index(name)
    return text[pos:text.index("\n}", pos) + 2]


with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp)
    directory = tree / "sound/soc/codecs"
    directory.mkdir(parents=True)
    for name in ("cs35l41.c", "cs35l41.h", "cs35l41-lib.c"):
        shutil.copyfile(src / "sound/soc/codecs" / name, directory / name)
    subprocess.run(["git", "apply", root / "patches/sound/cs35l41.patch"], cwd=tree, check=True)
    codec = (directory / "cs35l41.c").read_text()
    dapm = (src / "include/sound/soc-dapm.h").read_text()
    widgets = codec.split("cs35l41_dapm_widgets[] = {", 1)[1].split("};", 1)[0]
    if '"Main AMP"' in widgets:
        raise RuntimeError("Main AMP must be selected once per codec at probe")
    macros = []
    for name in ("INIT_REG_VAL", "OUT_DRV", "OUT_DRV_E"):
        start = dapm.index("#define SND_SOC_DAPM_" + name + "(")
        end = dapm.index("\n", start)
        while dapm[end - 1] == "\\":
            end = dapm.index("\n", end + 1)
        macros.append(dapm[start:end])
    cirrus = (src / "drivers/firmware/cirrus/cs_dsp.c").read_text()
    wm = (src / "sound/soc/codecs/wm_adsp.c").read_text()
    header = (src / "include/linux/firmware/cirrus/wmfw.h").read_text()
    chip = (src / "include/sound/cs35l41.h").read_text()
    mailbox = function(chip, "enum cs35l41_cspl_mbox_status {") + ";"
    code = [stub, *macros, "\n".join(line for line in header.splitlines()
                            if line.startswith(("#define WMFW_CTL_", "#define WMFW_ADSP2_XM ",
                                                "#define WMFW_ADSP2_YM ", "#define WMFW_HALO_"))),
            function(cirrus, "struct cs_dsp_coeff_ctl *cs_dsp_get_ctl("),
            function(cirrus, "static const struct cs_dsp_region *cs_dsp_find_region("),
            function(cirrus, "static unsigned int cs_dsp_halo_region_to_reg("),
            function(cirrus, "int cs_dsp_write_data_word("),
            function(cirrus, "int cs_dsp_read_raw_data_block("),
            function(cirrus, "int cs_dsp_read_data_word("),
            function(cirrus, "static int cs_dsp_coeff_sync_controls("),
            function(wm, "static int wm_adsp_pre_run("),
            function(cirrus, "int cs_dsp_run("),
            "#define U32_MAX UINT32_MAX", mailbox, playback,
            codec[codec.index("enum cs35l41_dsp_owner {"):codec.index("static const struct snd_kcontrol_new pcm_source_mux")],
            codec[codec.index("/* PDX215 protection"):codec.index("static void cs35l41_component_remove(")],
            codec[codec.index("static int cs35l41_halo_state("):codec.index("/* PDX215 protection runs")],
            # The powered pair and shutdown paths are exercised in protection.py.
            "static void cs35l41_pdx_detach(struct cs35l41_private *amp) {}",
            function(codec, "static int cs35l41_hw_free("),
            exercise]
    binary = tree / "calibration"
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Werror",
                    "-x", "c", "-", "-o", binary], input="\n".join(code), text=True, check=True)
    subprocess.run([binary], check=True)
