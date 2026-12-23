# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual patched stereo setup against two in-memory register maps."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()


def extract(code, start, end="\n}"):
    pos = code.index(start)
    return code[pos:code.index(end, pos) + (2 if end == "\n}" else 0)]


stub = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#define ENOTSUPP ENOTSUP
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define dev_err(...) ((void)0)
#define dev_dbg(...) ((void)0)
enum { CS35L41_CLKID_SCLK, CS35L41_CLKID_LRCLK, CS35L41_CLKID_MCLK = 4 };
enum { SND_SOC_DAIFMT_BC_FC = 1, SND_SOC_DAIFMT_NB_NF = 2,
       SND_SOC_DAIFMT_I2S = 4, SND_SOC_DAIFMT_BP_FP = 8,
       SND_SOC_CLOCK_IN, SNDRV_PCM_STREAM_PLAYBACK = 0, SNDRV_PCM_STREAM_CAPTURE = 1, SENARY_MI2S_RX = 147 };
struct regmap { unsigned int values[0x10200 / 4]; };
struct device { const char *of_node; struct cs35l41_private *chip; };
struct cs35l41_hw_cfg { int bst_type, bst_ind, bst_cap, bst_ipk, dout_hiz; bool valid; };
struct cs_dsp { bool running; unsigned int fw_id_version; };
struct wm_adsp {
    bool preloaded;
    struct cs_dsp cs_dsp;
    const char *part, *system_name;
    unsigned fw;
    bool toggle_preload, fixed_firmware, bin_mandatory, control_add, pre_run;
};
struct cs35l41_private {
    struct device *dev;
    struct regmap *regmap;
    struct cs35l41_hw_cfg hw_cfg;
    struct wm_adsp dsp;
    bool pdx_blocked;
};
struct snd_soc_component { const char *name_prefix; struct cs35l41_private chip; };
struct snd_soc_dai {
    struct snd_soc_component *component;
    struct device *dev;
    unsigned int id, bclk_ratio, fmt;
};
struct sm8250_snd_data {
    bool pdx215_bclk_requested;
    struct device *dev;
    int *speaker_pins, *speaker_idle, *speaker_active;
};
struct snd_soc_pcm_runtime {
    struct snd_soc_dai cpu, codec[2];
    int count;
    struct sm8250_snd_data *card;
};
#define snd_soc_card_get_drvdata(c) (c)
struct snd_pcm_substream {
    int stream;
    struct snd_soc_pcm_runtime *rtd;
    struct snd_pcm_runtime *runtime;
    const struct snd_pcm_ops *ops;
};
struct snd_pcm_hw_params { unsigned rate, width, channels; };
#define snd_soc_substream_to_rtd(s) ((s)->rtd)
#define SNDRV_PCM_FORMAT_S24_LE 24
#define params_format(p) ((p)->width)
#define params_physical_width(p) ((p)->width == 24 ? 32 : (p)->width)
#define sm8250_mi2s_bclk_id(id) ((id)==SENARY_MI2S_RX ? 0x10d : -EINVAL)
#define params_rate(p) ((p)->rate)
#define params_width(p) ((p)->width)
#define params_channels(p) ((p)->channels)
#define snd_soc_component_get_drvdata(c) (&(c)->chip)
#define snd_soc_rtd_to_cpu(r,i) (&(r)->cpu)
#define of_device_is_compatible(n,c) (!strcmp(n,c))
static bool xperia=true;
#define of_machine_is_compatible(c) (xperia && !strcmp(c,"sony,pdx215-generic"))
enum { SND_SOC_DPCM_TRIGGER_PRE, SND_SOC_DPCM_TRIGGER_POST };
struct snd_soc_dai_link {
    bool dynamic, no_pcm;
    int trigger[2], init, exit, be_hw_params_fixup;
    const int *ops;
};
struct snd_soc_card { struct snd_soc_dai_link links[3]; };
#define for_each_card_prelinks(c,i,l) for ((i)=0; (i)<3 && ((l)=&(c)->links[i]); (i)++)
static const int sm8250_snd_init=1, sm8250_snd_exit=2, sm8250_be_hw_params_fixup=3, sm8250_be_ops=4;
#define for_each_rtd_codec_dais(r,i,d) \
    for ((i)=0; (i)<(r)->count && ((d)=&(r)->codec[i]); (i)++)
static unsigned writes, fail_at;
static int regmap_update_bits(struct regmap *m, unsigned reg, unsigned mask, unsigned v)
{
    assert(reg % 4 == 0 && reg / 4 < ARRAY_SIZE(m->values));
    if (++writes == fail_at)
        return -EIO;
    m->values[reg/4] = (m->values[reg/4] & ~mask) | (v & mask);
    return 0;
}
#define regmap_write(m,r,v) regmap_update_bits(m,r,~0U,v)
#define regmap_write_bits regmap_update_bits
#define dev_get_drvdata(dev) ((dev)->chip)
#define regcache_cache_only(m,only) assert(!(only))
#define cs35l41_exit_hibernate(d,m) (0)
#define dev_err_probe(d,r,...) ((void)0)
static unsigned key_calls, fail_key, sync_calls, otp_calls, errata_calls, stop_calls;
static int sync_error, otp_error, errata_error, stop_error;
static bool unlocked, lock_stuck;
static int regcache_sync(struct regmap *m)
{
    assert(unlocked);
    sync_calls++;
    return sync_error;
}
static unsigned dsp_syncs;
#define wm_adsp_hibernate(d,on) do { assert(!(on) && !unlocked); dsp_syncs++; } while (0)
#define fallthrough __attribute__((fallthrough))
static int unexpected_boost_mode(void) { assert(false); return -EINVAL; }
#define regmap_multi_reg_write(m,s,n) unexpected_boost_mode()
static int snd_soc_dai_set_fmt(struct snd_soc_dai *d, unsigned fmt)
{
    d->fmt = fmt;
    return 0;
}
#define snd_soc_component_set_sysclk cs35l41_component_set_sysclk
#define snd_soc_dai_set_channel_map cs35l41_set_channel_map
"""

protected_regs = r"""
struct reg_sequence { unsigned reg, def, delay_us; };
#undef regmap_multi_reg_write
static int regmap_multi_reg_write(struct regmap *m,const struct reg_sequence *seq,unsigned n)
{
    assert(n==2);
    bool opening=seq[0].def==0x55;
    assert(seq[0].def==(opening ? 0x55 : 0xcc) && seq[1].def==(opening ? 0xaa : 0x33));
    for (unsigned i=0;i<n;i++) {
        assert(seq[i].reg==CS35L41_TEST_KEY_CTL);
        if (++key_calls==fail_key || (lock_stuck && !opening)) return -EREMOTEIO;
    }
    unlocked=opening;
    return 0;
}
static int cs35l41_otp_unpack(struct device *d,struct regmap *m)
{
    assert(unlocked);
    otp_calls++;
    return otp_error;
}
static int stop_dsp(unsigned reg, unsigned value)
{
    assert(unlocked && reg==CS35L41_DSP1_CCM_CORE_CTRL && value==0);
    stop_calls++;
    return stop_error;
}
static const struct reg_sequence cs35l41_reva0_errata_patch[1], cs35l41_revb0_errata_patch[1],
    cs35l41_revb2_errata_patch[1];
static int regmap_register_patch(struct regmap *m,const struct reg_sequence *seq,unsigned n)
{
    assert(unlocked && seq==cs35l41_revb2_errata_patch && n);
    errata_calls++;
    return errata_error;
}
#undef dev_err
#define dev_err(d,fmt,...) ((void)sizeof(printf(fmt, ##__VA_ARGS__)))
#undef regmap_write
#define regmap_write(m,r,v) stop_dsp(r,v)
"""

power = r"""
#undef regmap_multi_reg_write
#define regmap_multi_reg_write(m,s,n) ((void)(s), unexpected_boost_mode())
#define cs35l41_safe_to_active_start NULL
#define cs35l41_safe_to_active_en_spk NULL
#define cs35l41_active_to_safe_start NULL
#define cs35l41_active_to_safe_end NULL
#define BIT(n) (1U << (n))
#define GENMASK(h,l) ((~0U << (l)) & (~0U >> (31-(h))))
#define cs35l41_set_cspl_mbox_cmd(d,m,c) unexpected_boost_mode()
static unsigned status;
static bool timeout;
static int regmap_read(struct regmap *m, unsigned reg, unsigned *out)
{
    assert(reg==CS35L41_PWR_CTRL1);
    *out=m->values[reg/4];
    return 0;
}
static int power_update(struct regmap *m,unsigned reg,unsigned mask,unsigned value)
{
    assert(reg==CS35L41_PWR_CTRL1 && mask==1 && value<=1);
    int ret=regmap_update_bits(m,reg,mask,value);
    if (!ret && !timeout) status |= value ? CS35L41_PUP_DONE_MASK : CS35L41_PDN_DONE_MASK;
    return ret;
}
static int clear_irq(unsigned reg,unsigned bits)
{
    assert(reg==CS35L41_IRQ1_STATUS1);
    assert(bits==CS35L41_PUP_DONE_MASK || bits==CS35L41_PDN_DONE_MASK);
    if (++writes==fail_at) return -EREMOTEIO;
    status &= ~bits;
    return 0;
}
#undef regmap_write
#define regmap_write(m,r,v) clear_irq(r,v)
#define regmap_update_bits power_update
#define regmap_read_poll_timeout(m,r,v,ok,t,l) \
    (assert((r)==CS35L41_IRQ1_STATUS1), (v)=status, (ok) ? 0 : -ETIMEDOUT)
"""

events = r"""
#define SND_SOC_DAPM_PRE_PMU 1
#define SND_SOC_DAPM_POST_PMD 2
struct snd_soc_dapm_widget {struct snd_soc_component *dapm; const char *name;};
struct snd_kcontrol;
#define snd_soc_dapm_to_component(d) (d)
static unsigned event_fail, event_calls;
static int regmap_multi_reg_write_bypassed(struct regmap *m,const struct reg_sequence *s,unsigned n)
{
    assert(n==5 && s[2].reg==0x2084);
    assert(s[0].def==0x55 && s[1].def==0xaa && s[3].def==0xcc && s[4].def==0x33);
    assert(s[2].def==0x002f1aa0 || s[2].def==0x002f1aa3);
    if (s[2].def==0x002f1aa0) assert(!writes);
    else assert(writes);
    for (unsigned i=0;i<n;i++) {
        if (++event_calls==event_fail) return -ENXIO;
        if (i==1) unlocked=true;
        if (i==4) unlocked=false;
    }
    return 0;
}
"""

power_test = r"""
#undef regmap_update_bits
#undef regmap_write
#define regmap_write(m,r,v) regmap_update_bits(m,r,~0U,v)
static void check_protected(void)
{
    struct device dev={"cirrus,cs35l41"};
    struct regmap map={0};
    struct snd_soc_component c={.chip={.regmap=&map,.dev=&dev,
        .hw_cfg={CS35L41_INT_BOOST,1000,15,4000}}};
    struct snd_soc_dapm_widget w={&c};
    dev.chip=&c.chip;
    c.chip.dsp.preloaded=c.chip.dsp.cs_dsp.running=true;
    for (fail_key=0;fail_key<=4;fail_key++) {
        key_calls=otp_calls=stop_calls=errata_calls=0;
        assert(cs35l41_apply_otp(&c.chip,0xb2)==(fail_key ? -EREMOTEIO : 0));
        assert(!unlocked && key_calls==(fail_key ? fail_key+2 : 4));
        assert(otp_calls==(!fail_key || fail_key>2));
        assert(stop_calls==otp_calls && errata_calls==otp_calls);
        key_calls=sync_calls=writes=dsp_syncs=0;
        assert(cs35l41_runtime_resume(&dev)==(fail_key ? -EREMOTEIO : 0));
        assert(!unlocked && key_calls==(fail_key ? fail_key+2 : 4));
        assert(sync_calls==otp_calls && writes==(fail_key ? 0 : 4));
        assert(dsp_syncs==!fail_key);
    }
    fail_key=0;
    writes=otp_calls=0;
    errata_error=-EIO;
    assert(cs35l41_apply_otp(&c.chip,0xb2)==-EIO && !unlocked && !otp_calls);
    stop_error=-ETIMEDOUT;
    assert(cs35l41_apply_otp(&c.chip,0xb2)==-EIO && !unlocked && !otp_calls);
    errata_error=0;
    assert(cs35l41_apply_otp(&c.chip,0xb2)==-ETIMEDOUT && !unlocked && !otp_calls);
    stop_error=0;
    assert(cs35l41_apply_otp(&c.chip,0xff)==-EINVAL && !unlocked && !otp_calls);
    sync_error=otp_error=-ENODATA;
    assert(cs35l41_apply_otp(&c.chip,0xb2)==-ENODATA && !unlocked && otp_calls==1);
    assert(cs35l41_runtime_resume(&dev)==-ENODATA && !unlocked && !writes);
    key_calls=0;
    lock_stuck=true;
    assert(cs35l41_runtime_resume(&dev)==-ENODATA && unlocked && key_calls==4 && !writes);
    assert(!dsp_syncs);
    lock_stuck=unlocked=false;
    sync_error=otp_error=0;
    for (unsigned up=0;up<2;up++) {
        for (event_fail=0;event_fail<=5;event_fail++) {
            int event=up ? SND_SOC_DAPM_PRE_PMU : SND_SOC_DAPM_POST_PMD;
            map.values[CS35L41_PWR_CTRL1/4]=!up;
            key_calls=event_calls=writes=status=0;
            assert(cs35l41_main_amp_event(&w,NULL,event)==(event_fail ? -ENXIO : 0));
            assert(!unlocked && key_calls==(event_fail ? 2 : 0));
            assert(writes==((up && event_fail) ? 0 : 2));
            assert(map.values[CS35L41_PWR_CTRL1/4]==(up && !event_fail));
        }
    }
    event_fail=3;
    fail_at=1;
    writes=event_calls=0;
    map.values[CS35L41_PWR_CTRL1/4]=1;
    assert(cs35l41_main_amp_event(&w,NULL,SND_SOC_DAPM_POST_PMD)==-EIO);
    assert(event_calls==3 && !unlocked);
    event_fail=fail_at=writes=0;
    puts("CS35L41: probe, OTP, resume, ten partial power sequences and relock errors OK");
}
static void check_global(void)
{
    struct regmap map={0};
    struct device dev={"cirrus,cs35l41"};
    for (unsigned enable=0;enable<2;enable++) {
        for (fail_at=0;fail_at<=2;fail_at++) {
            writes=0;
            map.values[CS35L41_PWR_CTRL1/4]=!enable;
            status=CS35L41_TEMP_WARN;
            int rc=cs35l41_global_enable(&dev,&map,CS35L41_INT_BOOST,enable,NULL);
            assert(rc==(fail_at==1 ? -EIO : fail_at==2 ? -EREMOTEIO : 0));
            assert(writes==(fail_at==1 ? 1 : 2));
            assert(map.values[CS35L41_PWR_CTRL1/4]==(fail_at==1 ? !enable : enable));
            assert(!map.values[CS35L41_PWR_CTRL2/4]);
            assert(status==(CS35L41_TEMP_WARN | (fail_at==2 ?
                (enable ? CS35L41_PUP_DONE_MASK : CS35L41_PDN_DONE_MASK) : 0)));
        }
        map.values[CS35L41_PWR_CTRL1/4]=!enable;
        timeout=true;
        status=writes=0;
        fail_at=2;
        assert(cs35l41_global_enable(&dev,&map,CS35L41_INT_BOOST,enable,NULL)==-ETIMEDOUT);
        assert(writes==2 && !map.values[CS35L41_PWR_CTRL2/4]);
        timeout=false;
    }
    writes=fail_at=0;
    puts("CS35L41: simulated global transitions, power IRQ acknowledgement and timeout OK");
}
"""

clock = r"""
#define cs35l41_cal_control_add true
#define cs35l41_cal_pre_run true
#define cs35l41_configure_cs_dsp(...) ((void)0)
#define cs35l41_write_fs_errata(...) 0
#define wm_halo_init(dsp) 0
static unsigned removed;
#define wm_adsp2_remove(dsp) removed++
static unsigned cpu_clock, clock_calls, sdw_shutdowns;
static bool clock_timeout, release_timeout, standalone;
static int pins, active, idle, init_error;
static bool wrong_tuning, fail_active, fail_idle, driving;
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENODEV)
#define PINCTRL_STATE_DEFAULT "default"
static int *devm_pinctrl_get(struct device *d) { return init_error==1 ? NULL : &pins; }
static int *pinctrl_lookup_state(int *p, const char *name)
{
    assert(p==&pins);
    if (!strcmp(name,"default")) return init_error==2 ? NULL : &idle;
    assert(!strcmp(name,"speaker"));
    return init_error==3 ? NULL : &active;
}
static int pinctrl_select_state(int *p, int *state)
{
    assert(p==&pins && (state==&active || state==&idle));
    if (state==&idle && fail_idle) return -EIO;
    driving=state==&active;
    return driving && fail_active ? -EIO : 0;
}
static int of_property_match_string(const char *node, const char *key, const char *value)
{
    assert(!strcmp(key,"cirrus,subsystem-id") && !strcmp(value,"sony-pdx215"));
    return wrong_tuning ? -EINVAL : 0;
}
struct snd_soc_dapm_context {int id;};
static struct snd_soc_dapm_context card_dapm;
#define snd_soc_card_to_dapm(c) (&card_dapm)
#define SND_SOC_DAPM_SINK(n) { .name=n }
struct snd_soc_dapm_route {const char *sink,*control,*source;};
static int snd_soc_dapm_new_controls(struct snd_soc_dapm_context *ctx,
                                     const struct snd_soc_dapm_widget *w, unsigned count)
{
    assert(ctx==&card_dapm && count==1 && !strcmp(w->name,"Speaker RX"));
    return init_error==4 ? -ENOMEM : 0;
}
static int snd_soc_dapm_add_routes(struct snd_soc_dapm_context *ctx,
                                   const struct snd_soc_dapm_route *r, unsigned count)
{
    assert(ctx==&card_dapm && count==2);
    for (unsigned i=0;i<2;i++) {
        assert(!strcmp(r[i].sink,"Speaker RX") && !r[i].control);
        assert(!strcmp(r[i].source,i ? "R ASPRX1" : "L ASPRX1"));
    }
    return init_error==5 ? -ENOENT : 0;
}
static void qcom_snd_sdw_shutdown(struct snd_pcm_substream *s)
{
    assert(s->rtd->cpu.id != SENARY_MI2S_RX);
    sdw_shutdowns++;
}
static int snd_soc_dai_set_sysclk(struct snd_soc_dai *d, int id, unsigned freq, int dir)
{
    if (d->component) {
        assert(standalone || cpu_clock == 3072000);
        return cs35l41_dai_set_sysclk(d, id, freq, dir);
    }
    assert(id == 0x10d && dir == SNDRV_PCM_STREAM_PLAYBACK);
    if (freq) assert(driving);
    cpu_clock = freq;
    clock_calls++;
    return (freq ? clock_timeout : release_timeout) ? -ETIMEDOUT : 0;
}
"""

exercise = r"""
static void check_feedback_power(void)
{
    struct regmap map = {0};
    unsigned *power = &map.values[CS35L41_PWR_CTRL2/4];

    /* Independent PWR_CTRL2 oracle: five monitor ADCs, internal boost, AMP_EN clear. */
    writes=fail_at=0;
    assert(!cs35l41_pdx_feedback(&map,true) && *power==0x3720);
    for (unsigned bit=1;bit<=0x2000;bit<<=1) {
        if (!(bit & 0x3701)) continue;
        feedback_flip=bit;
        assert(cs35l41_pdx_feedback(&map,true)==-EIO);
    }
    feedback_flip=0;
    assert(!cs35l41_pdx_feedback(&map,false) && *power==0x20);
    fail_at=writes+1;
    assert(cs35l41_pdx_feedback(&map,true)==-EIO && *power==0x20);
    writes=fail_at=0;
    puts("CS35L41: five feedback ADCs, lost monitor bits and unexpected AMP_EN OK");
}
static void check_sources(void)
{
    for (unsigned sony=0; sony<=1; sony++) {
        for (fail_at=0; fail_at<=4; fail_at++) {
            struct regmap map={0};
            struct cs35l41_private chip={.regmap=&map, .hw_cfg={CS35L41_INT_BOOST}};
            chip.dsp.system_name=sony ? "sony-pdx215" : "other";
            removed=writes=0;
            assert(cs35l41_dsp_init(&chip)==(fail_at ? -EIO : 0));
            assert(removed==!!fail_at && writes==(fail_at ? fail_at : 4));
            if (fail_at) continue;
            assert(map.values[CS35L41_DSP1_RX5_SRC/4]==0x28);
            assert(map.values[CS35L41_DSP1_RX6_SRC/4]==(sony ? 0x21 : 0x29));
            assert(map.values[CS35L41_DSP1_RX7_SRC/4]==0x3a);
            assert(map.values[CS35L41_DSP1_RX8_SRC/4]==0x3b);
        }
    }
    writes=fail_at=0;
    puts("CS35L41: Sony Class H target, generic boost monitor and routing errors OK");
}
static int setup(struct snd_soc_pcm_runtime *r)
{
    struct snd_pcm_hw_params params = {48000, 24, 2};
    struct snd_pcm_substream stream = {SNDRV_PCM_STREAM_PLAYBACK, r};
    int ret = pdx215_speaker_startup(r);
    if (ret) return ret;
    ret = sm8250_snd_hw_params(&stream, &params);
    if (ret) return ret;
    for (int i=0; i<2; i++) {
        ret = cs35l41_pcm_hw_params(&stream, &params, &r->codec[i]);
        if (ret) return ret;
    }
    return 0;
}
static void check_boost(void)
{
    struct device dev = {"cirrus,cs35l41"};
    struct regmap map = {0};
    struct cs35l41_private chip = {
        .dev=&dev, .regmap=&map, .hw_cfg={CS35L41_INT_BOOST,1000,15,4000}
    };
    dev.chip=&chip;
    assert(!cs35l41_runtime_resume(&dev) && !writes);
    chip.dsp.preloaded=true;
    assert(!cs35l41_runtime_resume(&dev) && !writes);
    chip.dsp.cs_dsp.running=true;
    for (fail_at=1; fail_at<=4; fail_at++) {
        writes=0;
        assert(cs35l41_runtime_resume(&dev)==-EIO && writes==fail_at);
        assert(!map.values[CS35L41_PWR_CTRL2/4]);
    }
    writes=fail_at=0;
    assert(!cs35l41_runtime_resume(&dev) && writes==4);
    assert(map.values[CS35L41_BSTCVRT_COEFF/4]==0x2424);
    assert(map.values[CS35L41_BSTCVRT_SLOPE_LBST/4]==0x7500);
    assert(map.values[CS35L41_BSTCVRT_PEAK_CUR/4]==0x40);
    assert(map.values[CS35L41_PWR_CTRL2/4]==0x20 && !map.values[CS35L41_PWR_CTRL1/4]);
    writes=0;
    chip.hw_cfg.bst_ipk=0;
    assert(cs35l41_runtime_resume(&dev)==-EINVAL && !writes);
    puts("CS35L41: idle resume, internal boost, four write errors and invalid current OK");
}
static void check_pdata(void)
{
    struct regmap map={0};
    struct device dev={"cirrus,cs35l41"};
    struct cs35l41_private chip={.dev=&dev, .regmap=&map,
        .hw_cfg={CS35L41_INT_BOOST,1000,15,4000,3,true}};
    unsigned *hiz=&map.values[CS35L41_SP_HIZ_CTRL/4];
    *hiz=0x82;
    for (fail_at=1;fail_at<=5;fail_at++) {
        writes=0;
        assert(cs35l41_set_pdata(&chip)==-EIO && writes==fail_at && *hiz==0x82);
    }
    writes=fail_at=0;
    assert(!cs35l41_set_pdata(&chip) && writes==5 && *hiz==0x83);
    chip.hw_cfg.dout_hiz=-1;
    writes=0;
    assert(!cs35l41_set_pdata(&chip) && writes==4 && *hiz==0x83);
    const int modes[]={CS35L41_INT_BOOST, CS35L41_SHD_BOOST_PASS, CS35L41_SHD_BOOST_ACTV};
    for (unsigned i=0;i<ARRAY_SIZE(modes);i++) {
        chip.hw_cfg.bst_type=modes[i];
        unsigned *pll=&map.values[CS35L41_IRQ1_MASK3/4];
        *pll=~0U;
        for (fail_at=1;fail_at<=(i ? 2 : 1);fail_at++) {
            writes=0;
            assert(cs35l41_set_irq_masks(&chip)==-EIO && writes==fail_at && *pll==~0U);
        }
        writes=fail_at=0;
        assert(!cs35l41_set_irq_masks(&chip) && writes==(i ? 2 : 1));
        assert(map.values[CS35L41_IRQ1_MASK1/4]==CS35L41_INT1_MASK_DEFAULT);
        assert(*pll==(i ? ~CS35L41_INT3_PLL_LOCK_MASK : ~0U));
    }
    writes=fail_at=0;
    chip.hw_cfg.bst_type=CS35L41_INT_BOOST;
    chip.dsp.fixed_firmware=true;
    assert(!cs35l41_set_irq_masks(&chip) && writes==1);
    assert(map.values[CS35L41_IRQ1_MASK1/4]==~CS35L41_PDX_FAULTS);
    assert(!(map.values[CS35L41_IRQ1_MASK1/4] & CS35L41_TEMP_WARN));
    writes=0;
    puts("CS35L41: SDOUT high impedance, IRQ masks and write failures OK");
}
static void check_slots(void)
{
    struct regmap map={0};
    struct device dev={"cirrus,cs35l41"};
    const unsigned rx[]={1, 0}, tx[]={0, 1, 2, 63};
    unsigned bad[]={0, 0, 0, 0};
    unsigned *r=&map.values[CS35L41_SP_FRAME_RX_SLOT/4];
    unsigned *t=&map.values[CS35L41_SP_FRAME_TX_SLOT/4];
    *r=0xabcdc0c0;
    *t=0xc0c0c0c0;
    writes=fail_at=0;
    /* A large slot can spill into the next field even after masking. */
    for (unsigned i=0;i<4;i++) {
        bad[i]=i ? 64 : 0x100;
        assert(cs35l41_set_channels(&dev,&map,4,bad,2,rx)==-EINVAL);
        if (i<2) assert(cs35l41_set_channels(&dev,&map,4,tx,2,bad)==-EINVAL);
        bad[i]=0;
    }
    assert(cs35l41_set_channels(&dev,&map,1,NULL,2,rx)==-EINVAL);
    assert(cs35l41_set_channels(&dev,&map,4,tx,1,NULL)==-EINVAL);
    assert(cs35l41_set_channels(&dev,&map,5,tx,2,rx)==-EINVAL);
    assert(cs35l41_set_channels(&dev,&map,4,tx,3,rx)==-EINVAL);
    assert(!cs35l41_set_channels(&dev,&map,0,NULL,0,NULL));
    assert(!writes && *r==0xabcdc0c0 && *t==0xc0c0c0c0);
    assert(!cs35l41_set_channels(&dev,&map,4,tx,2,rx));
    assert(writes==2 && *r==0xabcdc0c1 && *t==0xffc2c1c0);
    fail_at=3;
    assert(cs35l41_set_channels(&dev,&map,4,tx,0,NULL)==-EIO);
    writes=fail_at=0;
    puts("CS35L41: six-bit RX/TX slots, invalid maps and reserved bits OK");
}
int main(void)
{
    check_feedback_power();
    struct snd_soc_card links = {.links={{.dynamic=true},{.no_pcm=true},{0}}};
    xperia=false;
    sm8250_add_be_ops(&links);
    assert(links.links[0].trigger[SNDRV_PCM_STREAM_PLAYBACK]==SND_SOC_DPCM_TRIGGER_PRE);
    xperia=true;
    sm8250_add_be_ops(&links);
    assert(links.links[0].trigger[SNDRV_PCM_STREAM_PLAYBACK]==SND_SOC_DPCM_TRIGGER_POST);
    assert(links.links[0].trigger[SNDRV_PCM_STREAM_CAPTURE]==SND_SOC_DPCM_TRIGGER_PRE);
    assert(links.links[1].ops==&sm8250_be_ops && !links.links[1].trigger[0]);
    assert(!links.links[2].ops && !links.links[2].trigger[0]);
    puts("PDX215: backend starts before Q6ASM on dynamic playback links only");
    check_completions();
    check_queue();
    check_slots();
    check_pdata();
    check_sources();
    check_boost();
    check_global();
    check_protected();
    struct device dev = {"cirrus,cs35l41"};
    struct regmap maps[2] = {0};
    struct snd_soc_component c[2] = {
        {"R", {&dev, &maps[0]}}, {"L", {&dev, &maps[1]}}
    };
    struct sm8250_snd_data card = {.dev=&dev};
    struct snd_soc_pcm_runtime r = {
        .card=&card,
        .count = 2, .codec = {{&c[0], &dev}, {&c[1], &dev}}
    };
    assert(!sm8250_is_pdx215_speaker(&r));
    r.cpu.id = SENARY_MI2S_RX;
    assert(sm8250_is_pdx215_speaker(&r));
    for (init_error=1;init_error<=5;init_error++)
        assert(pdx215_speaker_init(&r)==(init_error<=3 ? -ENODEV :
                                         init_error==4 ? -ENOMEM : -ENOENT));
    init_error=0;
    assert(!pdx215_speaker_init(&r));
    wrong_tuning=true;
    assert(setup(&r)==-EINVAL && !clock_calls && !driving);
    wrong_tuning=false;
    fail_active=true;
    assert(setup(&r)==-EIO && !clock_calls && !driving);
    fail_active=false;
    for (int i=0;i<2;i++) maps[i].values[CS35L41_SP_RATE_CTRL/4] = 0x128 + i;
    assert(!setup(&r));
    assert(cpu_clock == 3072000);
    assert(r.cpu.fmt == SND_SOC_DAIFMT_BP_FP);
    for (int i=0; i<2; i++) {
        unsigned *v = maps[i].values;
        assert(r.codec[i].fmt == 7 && r.codec[i].bclk_ratio == 64);
        assert(v[CS35L41_SP_FORMAT/4] == 32U << 24);
        assert(v[CS35L41_SP_RX_WL/4] == 24);
        assert(v[CS35L41_SP_FRAME_RX_SLOT/4] == (i ? 0x100 : 1));
        assert(v[CS35L41_GLOBAL_CLK_CTRL/4] == 3);
        assert(v[CS35L41_PLL_CLK_CTRL/4] == ((0x21U << 5) | 0x10));
        assert(v[CS35L41_SP_RATE_CTRL/4] == 0x121);
        assert(v[CS35L41_TST_FS_MON0/4] == (28 | 44 << 12));
    }
    unsigned total = writes;
    assert(total == 24);
    struct snd_pcm_substream stream = {SNDRV_PCM_STREAM_PLAYBACK, &r};
    assert(clock_calls == 1 && card.pdx215_bclk_requested && driving);
    fail_idle=true;
    sm8250_snd_shutdown(&stream);
    assert(driving && !cpu_clock);
    fail_idle=false;
    sm8250_snd_shutdown(&stream);
    assert(clock_calls == 2 && !cpu_clock && !card.pdx215_bclk_requested && !driving);
    clock_timeout = true;
    assert(setup(&r) == -ETIMEDOUT && !cpu_clock);
    assert(!card.pdx215_bclk_requested && clock_calls == 4 && !driving);
    release_timeout = true;
    assert(setup(&r) == -ETIMEDOUT);
    assert(card.pdx215_bclk_requested && clock_calls == 6 && !driving);
    clock_timeout = release_timeout = false;
    sm8250_snd_shutdown(&stream);
    assert(!cpu_clock && !card.pdx215_bclk_requested && clock_calls == 7);
    r.cpu.id = 0;
    sm8250_snd_shutdown(&stream);
    assert(sdw_shutdowns == 1 && clock_calls == 7);
    r.cpu.id = SENARY_MI2S_RX;
    for (fail_at=1; fail_at<=total; fail_at++) {
        writes = 0;
        assert(setup(&r) == -EIO && writes == fail_at);
        sm8250_snd_shutdown(&stream);
        assert(!cpu_clock && !card.pdx215_bclk_requested && !driving);
    }
    /* A failed second codec must undo the vote before link shutdown. */
    writes = 0;
    fail_at = 12;
    release_timeout = true;
    unsigned previous = clock_calls;
    assert(setup(&r) == -EIO && clock_calls == previous + 2 && card.pdx215_bclk_requested);
    release_timeout = false;
    sm8250_snd_shutdown(&stream);
    assert(!card.pdx215_bclk_requested && clock_calls == previous + 3);
    writes = fail_at = 0;
    c[0].name_prefix = "L";
    assert(setup(&r) == -EINVAL);
    c[0].name_prefix = NULL;
    assert(setup(&r) == -EINVAL);
    c[0].name_prefix = "R";
    r.count = 1;
    assert(setup(&r) == -EINVAL);
    r.count = 2;
    dev.of_node = "wrong";
    assert(setup(&r) == -EINVAL && writes == 0);
    dev.of_node = "cirrus,cs35l41";
    struct snd_soc_dai *d = &r.codec[0];
    struct snd_pcm_hw_params params = {48000,24,2};
    const struct snd_pcm_hw_params invalid[] = {
        {48000, 16, 2}, {48000, 32, 2}, {48000, 24, 1}, {44100, 24, 2}
    };
    for (unsigned i=0; i<ARRAY_SIZE(invalid); i++) {
        struct snd_pcm_hw_params p = invalid[i];
        assert(sm8250_snd_hw_params(&stream, &p) == -EINVAL);
    }
    standalone = true;
    assert(snd_soc_dai_set_bclk_ratio(d, 63) == -EINVAL);
    assert(!snd_soc_dai_set_bclk_ratio(d, 32));
    assert(cs35l41_pcm_hw_params(&stream,&params,d) == -EINVAL && writes == 0);
    unsigned *asp=&maps[0].values[CS35L41_SP_RATE_CTRL/4];
    assert(!snd_soc_dai_set_sysclk(d, CS35L41_CLKID_SCLK, 1536000, SND_SOC_CLOCK_IN));
    assert(*asp==0x11b);
    assert(!snd_soc_dai_set_sysclk(d, CS35L41_CLKID_MCLK, 3072000, SND_SOC_CLOCK_IN));
    assert(*asp==0x11b);
    assert(!snd_soc_dai_set_sysclk(d, CS35L41_CLKID_LRCLK, 3072000, SND_SOC_CLOCK_IN));
    assert(*asp==0x11b);
    assert(snd_soc_dai_set_sysclk(d, CS35L41_CLKID_SCLK, 12345, SND_SOC_CLOCK_IN)==-EINVAL);
    assert(*asp==0x11b);
    assert(!snd_soc_dai_set_bclk_ratio(d, 0));
    assert(!snd_soc_dai_set_sysclk(d, CS35L41_CLKID_SCLK, 3072000, SND_SOC_CLOCK_IN));
    assert(*asp==0x11b);
    assert(!cs35l41_pcm_hw_params(&stream,&params,d));
    assert(maps[0].values[CS35L41_SP_FORMAT/4] == 24U << 24);
    stream.stream = SNDRV_PCM_STREAM_CAPTURE;
    params.width = 16;
    assert(!cs35l41_pcm_hw_params(&stream,&params,d));
    assert(maps[0].values[CS35L41_SP_FORMAT/4] == ((24U << 24) | (16U << 16)));
    assert(maps[0].values[CS35L41_SP_TX_WL/4] == 16);
    puts("CS35L41: stereo slots, PLL, ASP rate, 24 I/O failures, BCLK release and timeout retry OK");
}
"""

# Exercise the driver's actual completion branches without APR hardware.
completion = r"""
typedef uint64_t phys_addr_t;
#define guard(t) (void)
#define atomic_set(p,v) (*(p)=(v))
#define lower_32_bits(v) ((u32)(v))
#define upper_32_bits(v) ((u32)((v)>>32))
#define ASM_WRITE_TOKEN_MASK 0xffff
enum { ASM_DATA_EVENT_READ_DONE_V2=1, ASM_DATA_EVENT_WRITE_DONE_V2,
       ASM_CLIENT_EVENT_DATA_READ_DONE, ASM_CLIENT_EVENT_DATA_WRITE_DONE,
       ASM_SYNC_IO_MODE=1 };
struct slot { phys_addr_t phys; };
#define READ_ONCE(v) (v)
struct port_state { struct slot *buf; u32 num_periods, hw_ptr, mem_map_handle; };
struct session { int io_mode, lock; struct port_state port[2]; };
static int complete(struct session *ac, u32 opcode, u32 token, void *payload, int size)
{
    struct port_state *port;
    struct { u32 token; } header={token}, *hdr=&header;
    struct { void *payload; int payload_size; } packet={payload,size}, *data=&packet;
    int ret=0, client_event=0;
    switch (opcode) {
    COMPLETION_CASES
    }
    return client_event;
done:
    return ret;
}
static void check_completions(void)
{
    struct slot slots[]={{0x100200000ULL},{0x100201000ULL}};
    struct session ac={.io_mode=ASM_SYNC_IO_MODE};
    struct asm_data_cmd_read_v2_done read={0,0x201000,1,7};
    struct asm_data_cmd_write_v2_done write={0x200000,1,9,0};
    struct port_state *capture=&ac.port[SNDRV_PCM_STREAM_CAPTURE];
    struct port_state *play=&ac.port[SNDRV_PCM_STREAM_PLAYBACK];
    *play=(struct port_state){slots,2,0,9};
    *capture=(struct port_state){slots,2,0,7};
    for (int n=-1;n<16;n++) {
        assert(complete(&ac,1,1,&read,n)==-EINVAL && !capture->hw_ptr);
        assert(complete(&ac,2,0,&write,n)==-EINVAL && !play->hw_ptr);
    }
    assert(complete(&ac,1,2,&read,16)==-EINVAL && !capture->hw_ptr);
    assert(complete(&ac,2,2,&write,16)==-EINVAL && !play->hw_ptr);
    read.status=write.status=1;
    assert(complete(&ac,1,1,&read,16)==-EIO && !capture->hw_ptr);
    assert(complete(&ac,2,0,&write,16)==-EIO && !play->hw_ptr);
    read.status=write.status=0;
    read.buf_addr_msw=write.buf_addr_msw=0;
    assert(complete(&ac,1,1,&read,16)==-EINVAL && !capture->hw_ptr);
    assert(complete(&ac,2,0,&write,16)==-EINVAL && !play->hw_ptr);
    read.buf_addr_msw=write.buf_addr_msw=1;
    assert(complete(&ac,2,1,&write,16)==-EINVAL && !play->hw_ptr);
    assert(complete(&ac,1,1,&read,16)==ASM_CLIENT_EVENT_DATA_READ_DONE && capture->hw_ptr==2);
    assert(complete(&ac,2,0x7800000,&write,16)==ASM_CLIENT_EVENT_DATA_WRITE_DONE && play->hw_ptr==1);
    /* A new mapping may reuse both the address and the ring index. */
    read.buf_addr_lsw=0x200000;
    write.buf_addr_lsw=0x201000;
    play->mem_map_handle=11;
    capture->mem_map_handle=12;
    assert(complete(&ac,1,0,&read,16)==-EINVAL && capture->hw_ptr==2);
    assert(complete(&ac,2,1,&write,16)==-EINVAL && play->hw_ptr==1);
    read.mem_map_handle=write.mem_map_handle=play->mem_map_handle=capture->mem_map_handle=0;
    assert(complete(&ac,1,0,&read,16)==-EINVAL && capture->hw_ptr==2);
    assert(complete(&ac,2,1,&write,16)==-EINVAL && play->hw_ptr==1);
    play->buf=capture->buf=NULL;
    assert(!complete(&ac,1,0,&read,16) && capture->hw_ptr==2);
    assert(!complete(&ac,2,1,&write,16) && play->hw_ptr==1);
    puts("Q6ASM: only matching PCM completions advance the pointer");
}
"""


queue = r"""
typedef unsigned long snd_pcm_uframes_t;
typedef long snd_pcm_sframes_t;
struct q6asm_dai_rtd {
    unsigned state, stream_id, pcm_count;
    void *audio_client;
    snd_pcm_uframes_t queue_ptr;
};
struct control { snd_pcm_uframes_t appl_ptr; };
struct snd_pcm_runtime {
    struct q6asm_dai_rtd *private_data;
    struct control *control;
    snd_pcm_uframes_t period_size, buffer_size, boundary;
    unsigned info;
};
#define SNDRV_PCM_INFO_NO_REWINDS 1
#define trace_applptr(...) ((void)0)
struct snd_pcm_ops { int (*ack)(struct snd_pcm_substream *); };
static unsigned xruns;
static void __snd_pcm_xrun(struct snd_pcm_substream *sub) { xruns++; }
APPLY_FUNCTION
#define Q6ASM_STREAM_RUNNING 1
static unsigned accepted, reject;
static int q6asm_write_async(void *client, unsigned stream, unsigned bytes, int a, int b, int c)
{
    assert(stream==1 && bytes==1920 && !a && !b && !c);
    if (reject && reject==accepted+1) return -EIO;
    accepted++;
    return 0;
}
ACK_FUNCTION
static int playback_ack(struct snd_pcm_substream *sub) { return q6asm_dai_ack(NULL,sub); }
static void check_queue(void)
{
    struct q6asm_dai_rtd prtd={1,1,1920};
    struct control ctrl={};
    struct snd_pcm_runtime rt={&prtd,&ctrl,480,3840,3840*16,SNDRV_PCM_INFO_NO_REWINDS};
    const struct snd_pcm_ops ops={playback_ack};
    struct snd_pcm_substream sub={.runtime=&rt,.ops=&ops};
    for (unsigned i=0;i<512;i++) {
        assert(!pcm_lib_apply_appl_ptr(&sub,(i*480+479)%rt.boundary) && accepted==i);
        assert(!pcm_lib_apply_appl_ptr(&sub,((i+1)*480)%rt.boundary) && accepted==i+1);
        assert(!q6asm_dai_ack(NULL,&sub) && accepted==i+1);
        assert(prtd.queue_ptr==ctrl.appl_ptr);
    }
    ctrl.appl_ptr=rt.boundary;
    assert(q6asm_dai_ack(NULL,&sub)==-EINVAL && !prtd.queue_ptr);
    ctrl.appl_ptr=rt.boundary-1;
    assert(q6asm_dai_ack(NULL,&sub)==-EPIPE && !prtd.queue_ptr);
    ctrl.appl_ptr=rt.buffer_size+1;
    assert(q6asm_dai_ack(NULL,&sub)==-EPIPE && !prtd.queue_ptr);
    assert(!xruns);
    for (unsigned fail=1;fail<=8;fail++) {
        ctrl.appl_ptr=prtd.queue_ptr=accepted=0;
        reject=fail;
        assert(pcm_lib_apply_appl_ptr(&sub,rt.buffer_size)==-EPIPE);
        assert(!ctrl.appl_ptr && xruns==fail && accepted==fail-1);
        assert(prtd.queue_ptr==accepted*rt.period_size);
    }
    puts("Q6ASM: 512 periods, boundary wraps, partial writes and ALSA XRUN on send errors OK");
}
"""


with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp)
    for path in ("codecs/cs35l41.c", "codecs/cs35l41.h", "codecs/cs35l41-lib.c",
                 "qcom/sm8250.c", "qcom/qdsp6/q6asm.c", "qcom/qdsp6/q6asm-dai.c"):
        target = tree / "sound/soc" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / target.relative_to(tree), target)
    for patch in ("cs35l41", "mi2s", "q6asm"):
        subprocess.run(["git", "apply", root / f"patches/sound/{patch}.patch"],
                       cwd=tree, check=True)
    header = (src / "include/sound/cs35l41.h").read_text()
    codec = (tree / "sound/soc/codecs/cs35l41.c").read_text()
    lib = (tree / "sound/soc/codecs/cs35l41-lib.c").read_text()
    machine = (tree / "sound/soc/qcom/sm8250.c").read_text()
    utils = (src / "sound/soc/soc-utils.c").read_text()
    ratio = extract((src / "sound/soc/soc-dai.c").read_text(), "int snd_soc_dai_set_bclk_ratio(")
    asm = (tree / "sound/soc/qcom/qdsp6/q6asm.c").read_text()
    dai = (tree / "sound/soc/qcom/qdsp6/q6asm-dai.c").read_text()
    cases = extract(asm, "case ASM_DATA_EVENT_WRITE_DONE_V2:", "case ASM_DATA_EVENT_RENDERED_EOS:")
    test = [
        stub,
        "typedef uint32_t u32;",
        extract(asm, "struct asm_data_cmd_read_v2_done {") + ";",
        extract(asm, "struct asm_data_cmd_write_v2_done {") + ";",
        completion.replace("COMPLETION_CASES", cases),
        queue.replace("ACK_FUNCTION", extract(dai, "static int q6asm_dai_ack("))
             .replace("APPLY_FUNCTION", extract((src / "sound/core/pcm_lib.c").read_text(),
                                                "int pcm_lib_apply_appl_ptr(")),
        "\n".join(line for line in header.splitlines()
                  if line.startswith("#define CS35L41_") and not line.endswith("\\")),
        extract(codec, "struct cs35l41_pll_sysclk_config", "static const DECLARE_TLV_DB_RANGE"),
        extract(lib, "int cs35l41_set_channels("),
        extract(header, "enum cs35l41_boost_type {") + ";",
        extract(lib, "static const unsigned char cs35l41_bst_k1_table",
                "static const struct reg_sequence cs35l41_safe_to_reset"),
        extract(lib, "int cs35l41_init_boost("),
        protected_regs,
        extract(lib, "int cs35l41_test_key_unlock("),
        extract(lib, "int cs35l41_test_key_lock("),
        extract(lib, "int cs35l41_register_errata_patch("),
        extract(codec, "static int cs35l41_relock("),
        extract(codec, "static int cs35l41_apply_otp("),
        extract(codec, "static int cs35l41_runtime_resume("),
        extract(header, "enum cs35l41_gpio1_func {") + ";",
        extract(lib, "#define CS35L41_FIRMWARE_OLD_VERSION", "\n"),
        power,
        extract(lib, "int cs35l41_global_enable("),
        events,
        extract(codec, "static const struct reg_sequence cs35l41_pup_patch", "static int cs35l41_relock("),
        extract(codec, "static int cs35l41_main_amp_event("),
        power_test,
        extract(codec, "static int cs35l41_set_channel_map("),
        extract(codec, "struct cs35l41_global_fs_config", "static int cs35l41_set_pdata"),
        extract(codec, "static int cs35l41_set_pdata("),
        extract(codec, "#define CS35L41_PDX_FAULTS", "/* The threaded IRQ may wake"),
        extract(codec, "static int cs35l41_set_irq_masks("),
        "#define soc_dai_ret(dai, ret) (ret)",
        "struct ops { int (*set_bclk_ratio)(struct snd_soc_dai *, unsigned); };",
        "static struct ops ops = {cs35l41_set_bclk_ratio}, *codec_ops = &ops;",
        ratio.replace("dai->driver->ops", "codec_ops"),
        clock,
        extract(codec, "static int cs35l41_dsp_init("),
        extract(utils, "int snd_soc_calc_frame_size("),
        extract(utils, "int snd_soc_calc_bclk("),
        extract(machine, "static bool sm8250_is_pdx215_speaker", "static int sm8250_snd_init"),
        extract(machine, "static void pdx215_release_bclk", "static int sm8250_be_hw_params_fixup"),
        extract(machine, "static int sm8250_snd_hw_params("),
        extract(machine, "static void sm8250_snd_shutdown("),
        extract(machine, "static void sm8250_add_be_ops("),
        extract((tree / "sound/soc/codecs/cs35l41.h").read_text(),
                "#define CS35L41_PDX_FEEDBACK", "#define CS35L41_PDX_MBOX_REPLY"),
        extract(codec, "#define CS35L41_PDX_BOOST", "\n"),
        """static unsigned feedback_flip;
        static int regmap_read_bypassed(struct regmap *map, unsigned reg, u32 *val)
        {
            assert(reg == CS35L41_PWR_CTRL2);
            *val = map->values[reg/4] ^ feedback_flip;
            return 0;
        }""",
        extract(codec, "static int cs35l41_pdx_feedback("),
        exercise,
    ]
    binary = tree / "mi2s"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Werror", "-x", "c", "-", "-o", binary],
                   input="\n".join(test), text=True, check=True)
    subprocess.run([binary], check=True)
