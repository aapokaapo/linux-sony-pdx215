# SPDX-License-Identifier: GPL-2.0-only
"""Run the CAMSS register mapping helper against full and Lite VFE layouts."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
patch, = (root / 'patches').rglob('camss.patch')
diff = patch.read_text()
added = '\n'.join(line[1:] for line in diff.splitlines() if line.startswith('+'))
start = added.index('static void __iomem *csid_map_registers')
helper = added[start:added.index('\n}', start) + 2]
assert 'csid->base = csid_map_registers(csid, pdev, res);' in added
offsets = re.findall(r'\.id = (\d+),\n\+\s+\.vfe_offset = (0x[0-9a-f]+),', diff)
assert offsets == [('0', '0x1200'), ('1', '0x1200'), ('2', '0x200'), ('3', '0x200')]

table = added[added.index('#define SM8350_CSIPHY'):added.index('#undef SM8350_VFE_LITE')]
table += '\n' + added[added.index('static const struct resources_icc icc_res_sm8350'):
                      added.index('\n};', added.index('static const struct camss_resources sm8350_resources')) + 3]
stub = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdbool.h>
typedef uint64_t u64;
typedef int64_t s64;
struct device { int dummy; };
struct camss_clock { const char *name; int nfreqs; unsigned freq[1]; int clk; };
struct csid_format_info { int bpp; };
static const struct csid_format_info fmt_stub = {10};
static int csid_ops_gen2, csid_formats_gen2, failed_clock, set_calls;
static long rounded;
#define csid_get_fmt_entry(...) (&fmt_stub)
#define camss_get_link_freq(entity,bpp,lanes) ((void)(bpp), 100000000)
#define camss_add_clock_margin(rate) ((void)(rate))
#define dev_err(d,...) ((void)(d))
#define clk_round_rate(clk,rate) rounded
static int clk_set_rate(int clk, unsigned rate)
{
    assert(rate == 400000000);
    set_calls++;
    return clk == failed_clock ? -EIO : 0;
}
#define __maybe_unused
static int csiphy_ops_sm8350, csiphy_formats_sdm845;
#define __iomem
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define CAMSS_8350 8350
#define IS_ERR(p) ((intptr_t)(p)<0)
#define PTR_ERR(p) ((intptr_t)(p))
struct resources_icc { const char *name; struct { unsigned avg, peak; } icc_bw_tbl; };
struct camss_resources {
    int version;
    const char *pd_name, *pm_clks[17];
    const struct camss_subdev_resources *csiphy_res, *csid_res, *vfe_res;
    const struct resources_icc *icc_res;
    unsigned icc_path_num, csiphy_num, csid_num, vfe_num;
};
struct camss {
    void *base[5];
    struct device *dev;
    const struct camss_resources *res;
    void *icc_path[4];
};
static int get_calls, fail_get;
static void *devm_of_icc_get(struct device *d, const char *name)
{
    static const char *names[] = {"cam_ahb", "cam_hf_0_mnoc", "cam_sf_0_mnoc", "cam_sf_icp_mnoc"};
    (void)d;
    assert(get_calls < 4 && !strcmp(names[get_calls], name));
    get_calls++;
    return fail_get == get_calls ? ERR_PTR(-EAGAIN) : &get_calls;
}
struct parent_dev_ops { void *(*get_base_address)(struct camss *, int); };
struct csid_subdev_resources {
    const struct parent_dev_ops *parent_dev_ops;
    unsigned vfe_offset;
    int id, is_lite, frame_sync_en;
    int *hw_ops, *formats;
};
static int vfe_ops_480, vfe_formats_rdi_845, vfe_formats_pix_845;
struct camss_subdev_resources {
    const char *reg[1];
    struct csid_subdev_resources csid;
    struct { const char *supply; int init_load_uA; } regulators[2];
    const char *clock[5], *interrupt[1];
    unsigned clock_rate[4][5];
    struct {
        int line_num, has_pd, is_lite;
        unsigned rdi_epoch[4];
        const char *pd_name;
        int *hw_ops, *formats_rdi, *formats_pix;
    } vfe;
    struct { int id; int *hw_ops, *formats; } csiphy;
};
struct csid_device {
    struct camss *camss;
    const struct csid_subdev_resources *res;
    int index, nclocks;
    struct camss_clock clock[2];
};
struct platform_device { void *named; };
static int named_calls, parent_calls;
static int csid_index(struct csid_device *c) { return c->index; }
static void *parent(struct camss *c, int index)
{
    assert(index >= 0 && index < 5);
    parent_calls++;
    return c->base[index];
}
static void *devm_platform_ioremap_resource_byname(struct platform_device *p, const char *name)
{
    assert(!strcmp(name, "csid0"));
    named_calls++;
    return p->named;
}
static const struct parent_dev_ops vfe_parent_dev_ops = {parent};
'''
test = r'''
int main(void)
{
    struct camss_resources r = sm8350_resources;
    struct camss bus = {.res = &r};
    const char *names[] = {"gcc_axi_hf", "gcc_axi_sf", "slow_ahb_src", "cpas_ahb",
                           "core_ahb", "camnoc_axi", "fast_ahb_src"};
    assert(r.version == CAMSS_8350 && !strcmp(r.pd_name, "top"));
    assert(r.csiphy_num == 6 && r.csiphy_res == csiphy_res_8350);
    assert(r.csid_num == 5 && r.csid_res == csid_res_8350);
    assert(r.vfe_num == 5 && r.vfe_res == vfe_res_8350);
    for (unsigned i=0; i<ARRAY_SIZE(names); i++)
        assert(!strcmp(r.pm_clks[i], names[i]));
    assert(!r.pm_clks[7] && r.icc_path_num == 4);
    for (int i=0; i<4; i++) {
        assert(r.icc_res[i].icc_bw_tbl.avg == (i==1 ? 10640000 : 0));
        assert(r.icc_res[i].icc_bw_tbl.peak == (i==1 ? 10640000 : i==0 ? 76 : 0));
    }
    for (fail_get=0; fail_get<=4; fail_get++) {
        get_calls = 0;
        assert(camss_icc_get(&bus) == (fail_get ? -EAGAIN : 0));
        assert(get_calls == (fail_get ? fail_get : 4));
    }
    r.icc_path_num++;
    get_calls = 0;
    assert(camss_icc_get(&bus) == -EINVAL && !get_calls);
    static unsigned char windows[5][0xd000];
    struct camss cam = {0};
    struct parent_dev_ops ops = {parent};
    struct camss_subdev_resources res = {.reg={"csid0"}, .csid={.parent_dev_ops=&ops}};
    struct platform_device dev = {windows[0]};
    struct csid_device c = {.camss=&cam, .res=&res.csid};
    const int full[] = {2, 3};

    _Static_assert(sizeof(csiphy_res_8350)/sizeof(csiphy_res_8350[0]) == 6, "PHY count");
    for (int i = 0; i < 6; i++) {
        const struct camss_subdev_resources *r = &csiphy_res_8350[i];
        char bank[24], timer[24];
        snprintf(bank, sizeof(bank), "csiphy%d", i);
        snprintf(timer, sizeof(timer), "csiphy%d_timer", i);
        assert(!strcmp(r->reg[0], bank) && !strcmp(r->interrupt[0], bank));
        assert(!strcmp(r->clock[0], bank) && !strcmp(r->clock[1], timer));
        assert(r->clock_rate[0][0] == 400000000 && r->clock_rate[1][0] == 300000000);
        assert(!strcmp(r->regulators[0].supply, "vdda-phy"));
        assert(!strcmp(r->regulators[1].supply, "vdda-pll"));
        assert(r->regulators[0].init_load_uA == 96400 && r->regulators[1].init_load_uA == 54000);
        assert(r->csiphy.id == i && r->csiphy.hw_ops == &csiphy_ops_sm8350);
        assert(r->csiphy.formats == &csiphy_formats_sdm845);
    }

    _Static_assert(sizeof(vfe_res_8350)/sizeof(vfe_res_8350[0]) == 5, "VFE count");
    for (int i = 0; i < 5; i++) {
        const struct camss_subdev_resources *r = &vfe_res_8350[i];
        const int lite = i >= 3;
        const unsigned full_rates[] = {338000000, 475000000, 600000000, 720000000, 0};
        const unsigned lite_rates[] = {400000000, 480000000, 0, 0, 0};
        char name[24], domain[16];
        snprintf(name, sizeof(name), lite ? "vfe_lite%d" : "vfe%d", lite ? i-3 : i);
        snprintf(domain, sizeof(domain), "ife%d", i);
        assert(!strcmp(r->reg[0], name) && !strcmp(r->interrupt[0], name));
        assert(r->vfe.line_num == (lite ? 4 : 3) && r->vfe.is_lite == lite);
        assert(r->vfe.is_lite == csid_res_8350[i].csid.is_lite);
        assert(r->vfe.has_pd == !lite);
        for (int j = 0; j < 4; j++)
            assert(r->vfe.rdi_epoch[j] == (lite || j == 3 ? 0 : 0x9a70U + 0x200U*j));
        assert(lite ? !r->vfe.pd_name : !strcmp(r->vfe.pd_name, domain));
        assert(r->vfe.hw_ops == &vfe_ops_480 && r->vfe.formats_rdi == &vfe_formats_rdi_845);
        assert(!strcmp(r->clock[2], lite ? "vfe_lite" : name));
        assert(!memcmp(r->clock_rate[2], lite ? lite_rates : full_rates, sizeof(full_rates)));
    }
    _Static_assert(sizeof(csid_res_8350)/sizeof(csid_res_8350[0]) == 5, "CSID count");
    for (int i = 0; i < 5; i++) {
        const struct camss_subdev_resources *r = &csid_res_8350[i];
        char irq[16], prefix[16], name[32];
        snprintf(irq, sizeof(irq), "csid%d", i);
        snprintf(prefix, sizeof(prefix), "vfe%d", i);
        if (i >= 3) strcpy(prefix, "vfe_lite");
        assert(!r->reg[0] && !strcmp(r->interrupt[0], irq));
        assert(r->csid.id == i && r->csid.is_lite == (i >= 3));
        assert(r->csid.frame_sync_en && r->csid.hw_ops == &csid_ops_gen2);
        assert(r->csid.formats == &csid_formats_gen2);
        assert(r->csid.parent_dev_ops == &vfe_parent_dev_ops);
        c.nclocks = 2;
        for (int j = 0; j < 2; j++) {
            snprintf(name, sizeof(name), "%s_%s", prefix, j ? "cphy_rx" : "csid");
            assert(!strcmp(r->clock[j], name));
            unsigned rate = r->clock_rate[j][0];
            assert(rate == (i >= 3 && j ? 0 : 400000000));
            c.clock[j] = (struct camss_clock){r->clock[j], !!rate, {rate}, j+1};
        }
        int votes = i < 3 ? 2 : 1;
        for (failed_clock = 0; failed_clock <= votes; failed_clock++) {
            set_calls = 0;
            assert(csid_set_clock_rates(&c) == (failed_clock ? -EIO : 0));
            assert(set_calls == (failed_clock ? failed_clock : votes));
        }
    }
    c.nclocks = 1;
    c.clock[0].name = "csi0";
    failed_clock = set_calls = 0;
    rounded = 0;
    assert(csid_set_clock_rates(&c) == -EINVAL && !set_calls);
    rounded = 400000000;
    assert(!csid_set_clock_rates(&c) && set_calls == 1);

    assert(csid_map_registers(&c, &dev, &res) == windows[0]);
    dev.named = ERR_PTR(-EBUSY);
    assert(csid_map_registers(&c, &dev, &res) == ERR_PTR(-EBUSY));
    assert(!parent_calls);
    for (int soc = 0; soc < 2; soc++) {
        for (int i = 0; i < full[soc] + 2; i++) {
            c.index = i;
            cam.base[i] = windows[i];
            res.csid.vfe_offset = i < full[soc] ? 0x1200 : 0x200;
            assert(csid_map_registers(&c, &dev, soc ? &csid_res_8350[i] : &res) ==
                   windows[i] + (i < full[soc] ? 4608 : 512));
        }
    }
    assert(parent_calls == 9 && named_calls == 2);
    cam.base[c.index] = NULL;
    assert(csid_map_registers(&c, &dev, &res) == ERR_PTR(-ENODEV));
    cam.base[c.index] = ERR_PTR(-EIO);
    assert(csid_map_registers(&c, &dev, &res) == ERR_PTR(-EIO));
    ops.get_base_address = NULL;
    assert(csid_map_registers(&c, &dev, &res) == ERR_PTR(-EINVAL));
    assert(parent_calls == 11 && named_calls == 2);
}
'''
pm_stub = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#define __maybe_unused
#define IS_ENABLED(config) (config)
#define CAMSS_CPU_LATENCY_US 100
#define dev_get_drvdata(d) ((d)->camss)
#define dev_err(...) (errors++)
struct icc_bw_tbl { unsigned avg, peak; };
struct resources_icc { const char *name; struct icc_bw_tbl icc_bw_tbl; };
struct resources { int icc_path_num; struct resources_icc icc_res[4]; };
struct camss { struct resources *res; int icc_path[4], cpu_latency; };
struct device { struct camss *camss; };
static int errors, fail_at, fail_again, calls, clk_error, clocks, active[4];
static bool sony;
static struct icc_bw_tbl applied[4];
static int icc_set_bw(int path, unsigned avg, unsigned peak)
{
    assert(path>=0 && path<4);
    assert(!CONFIG_PM_CLK || clocks);
    if (!sony)
        assert((!avg && !peak) || (avg==10+path && peak==20+path));
    calls++;
    if (calls==fail_at || calls==fail_again)
        return -EIO;
    applied[path] = (struct icc_bw_tbl){avg, peak};
    active[path] = !!peak;
    return 0;
}
#define cpu_latency_qos_add_request(p,n) do { assert(!*(p)); *(p)=(n); } while (0)
#define cpu_latency_qos_remove_request(p) do { assert(*(p)); *(p)=0; } while (0)
#if CONFIG_PM_CLK
static int pm_clk_resume(struct device *d)
{
    assert(!clocks);
    if (clk_error) return -EBUSY;
    clocks = 1;
    return 0;
}
static int pm_clk_suspend(struct device *d)
{
    assert(clocks);
    if (clk_error) return -EBUSY;
    clocks = 0;
    return 0;
}
#endif
'''
pm_test = r'''
static void check_sony(bool enabled)
{
    assert(applied[0].avg == 0 && applied[0].peak == (enabled ? 76 : 0));
    assert(applied[1].avg == (enabled ? 10640000 : 0));
    assert(applied[1].peak == applied[1].avg);
    for (int i = 2; i < 4; i++)
        assert(!applied[i].avg && !applied[i].peak);
}
static void check(struct camss *c, int on)
{
    assert(c->cpu_latency == on * CAMSS_CPU_LATENCY_US);
    assert(clocks == on * CONFIG_PM_CLK);
    for (int i=0; i<4; i++)
        assert(active[i] == (on && i<c->res->icc_path_num));
}
int main(void)
{
    struct resources res = {0};
    struct camss cam = {.res=&res, .icc_path={0,1,2,3}};
    struct device dev = {&cam};
    for (int i=0; i<4; i++)
        res.icc_res[i].icc_bw_tbl = (struct icc_bw_tbl){10+i,20+i};
    for (int count=0; count<=4; count++) {
        res.icc_path_num = count;
        for (int i=1; i<=count; i++) {
            calls = 0;
            fail_at = i;
            assert(camss_runtime_resume(&dev)==-EIO);
            assert(calls==2*i-1);
            check(&cam, 0);
        }
        fail_at = 0;
        if (CONFIG_PM_CLK) {
            clk_error = 1;
            assert(camss_runtime_resume(&dev)==-EBUSY);
            check(&cam, 0);
            clk_error = 0;
        }
        assert(!camss_runtime_resume(&dev));
        check(&cam, 1);
        for (int i=1; i<=count; i++) {
            calls = 0;
            fail_at = i;
            assert(camss_runtime_suspend(&dev)==-EIO);
            assert(calls==2*i-1);
            check(&cam, 1);
        }
        fail_at = 0;
        if (CONFIG_PM_CLK) {
            clk_error = 1;
            assert(camss_runtime_suspend(&dev)==-EBUSY);
            check(&cam, 1);
            clk_error = 0;
        }
        assert(!camss_runtime_suspend(&dev));
        check(&cam, 0);
    }
    assert(!errors && !clk_error);
    calls = 0;
    fail_at = 4;
    fail_again = 5;
    assert(camss_runtime_resume(&dev)==-EIO);
    assert(errors==1 && calls==7 && !active[0] && !active[1] && active[2]);
    assert(!clocks && !cam.cpu_latency);
    fail_at = fail_again = 0;
    assert(!camss_runtime_resume(&dev));
    assert(!camss_runtime_suspend(&dev));
    check(&cam, 0);

    /* AHB is peak-only and both SF paths stay idle during raw startup. */
    sony = true;
    for (int i = 0; i < 4; i++)
        res.icc_res[i] = icc_res_sm8350[i];
    for (int i = 1; i <= 4; i++) {
        calls = 0;
        fail_at = i;
        assert(camss_runtime_resume(&dev) == -EIO);
        check_sony(false);
        fail_at = 0;
        assert(!camss_runtime_resume(&dev));
        check_sony(true);
        calls = 0;
        fail_at = i;
        assert(camss_runtime_suspend(&dev) == -EIO);
        check_sony(true);
        fail_at = 0;
        assert(!camss_runtime_suspend(&dev));
        check_sony(false);
    }
}
'''


def check_camnoc(camcc, common, exe):
    """Exercise the actual QCOM lookup with the CAMNOC source table."""
    start = camcc.index('static const struct freq_tbl ftbl_cam_cc_camnoc_axi_clk_src[]')
    rates = camcc[start:camcc.index('\n};', start) + 3]
    start = common.index('const\nstruct freq_tbl *qcom_find_freq(')
    lookup = common[start:common.index('\n}', start) + 2]
    definitions = r'''
#include <stddef.h>
#include <assert.h>
enum { P_BI_TCXO, P_CAM_CC_PLL0_OUT_EVEN, P_CAM_CC_PLL0_OUT_ODD };
struct freq_tbl { unsigned freq, parent, div; };
#define F(hz, src, div, m, n) {hz, src, div}
'''
    test = r'''
int main(void)
{
    const struct freq_tbl *t = ftbl_cam_cc_camnoc_axi_clk_src;
    assert(t[0].freq == 19200000 && t[0].parent == P_BI_TCXO);
    assert(t[1].freq == 300000000 && t[1].parent == P_CAM_CC_PLL0_OUT_EVEN && t[1].div == 2);
    assert(t[2].freq == 400000000 && t[2].parent == P_CAM_CC_PLL0_OUT_ODD && t[2].div == 1);
    assert(!t[3].freq);
    assert(qcom_find_freq(t, 300000000) == t + 1);
    assert(qcom_find_freq(t, 300000001) == t + 2);
    assert(qcom_find_freq(t, 400000000) == t + 2);
    /* Sony CPAS turbo request exceeds the highest CAMNOC rate. */
    assert(qcom_find_freq(t, 480000000) == t + 2);
}
'''
    subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=definitions + rates + '\n' + lookup + test, text=True, check=True)
    subprocess.run([exe], check=True)


with tempfile.TemporaryDirectory() as tmp:
    repo = root if (root / 'kernel.version').exists() else root.parent
    source = Path(os.environ.get('LINUX_SRC', repo / 'linux-next'))
    work = Path(tmp)
    qcom = source / 'drivers/clk/qcom'
    check_camnoc((qcom / 'camcc-sm8350.c').read_text(), (qcom / 'common.c').read_text(),
                 work / 'camnoc')
    print('CAMNOC: Sony turbo request 480 MHz selects PLL0 odd at 400 MHz')
    for name in ('camss.c', 'camss-csid.c', 'camss-csid.h', 'camss-vfe.h'):
        shutil.copyfile(source / 'drivers/media/platform/qcom/camss' / name, work / name)
    subprocess.run(['git', 'apply', '-p6', patch], cwd=work, check=True)
    core = (work / 'camss-csid.c').read_text()
    start = core.index('static int csid_set_clock_rates(')
    clocks = core[start:core.index('\n}', start) + 2]
    platform = (work / 'camss.c').read_text()
    header = (source / 'include/linux/interconnect.h').read_text()
    conversion, = [line for line in header.splitlines() if line.startswith('#define Bps_to_icc(')]
    conversion += '\n'
    start = platform.index('static const struct resources_icc icc_res_sm8350')
    votes = platform[start:platform.index('\n};', start) + 3]
    start = platform.index('static int camss_icc_get(')
    acquire = platform[start:platform.index('\n}', start) + 2]
    exe = work / 'camss'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=conversion + stub + table + acquire + clocks + helper + test, text=True, check=True)
    subprocess.run([exe], check=True)
    start = platform.index('static int camss_vote_path(')
    pm = platform[start:platform.index('static const struct dev_pm_ops camss_pm_ops', start)]
    for enabled in (0, 1):
        subprocess.run(['cc', '-Wall', '-Werror', f'-DCONFIG_PM_CLK={enabled}',
                        '-x', 'c', '-', '-o', exe],
                       input=conversion + pm_stub + votes + pm + pm_test, text=True, check=True)
        subprocess.run([exe], check=True)
print('Sony VFE startup: AHB 0/76, HF 10640000/10640000 kB/s, SF idle, rollback OK')
print('SM8350: seven PM clocks, four ICC votes, lookup failures and path bounds OK')
print('CAMSS runtime PM: 0–4 interconnects, clock failures and vote rollback OK')
print('CAMSS: six PHY and five CSID/VFE pairs, clock errors, named CSID, 4 Titan 480 and 5 Titan 580 windows and parent errors OK')
