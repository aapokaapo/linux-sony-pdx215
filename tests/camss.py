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
struct camss { void *base[5]; struct device *dev; };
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
with tempfile.TemporaryDirectory() as tmp:
    repo = root if (root / 'kernel.version').exists() else root.parent
    source = Path(os.environ.get('LINUX_SRC', repo / 'linux-next'))
    work = Path(tmp)
    for name in ('camss.c', 'camss-csid.c', 'camss-csid.h'):
        shutil.copyfile(source / 'drivers/media/platform/qcom/camss' / name, work / name)
    subprocess.run(['git', 'apply', '-p6', patch], cwd=work, check=True)
    core = (work / 'camss-csid.c').read_text()
    start = core.index('static int csid_set_clock_rates(')
    clocks = core[start:core.index('\n}', start) + 2]
    exe = work / 'camss'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=stub + table + clocks + helper + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS: six PHY and five CSID/VFE pairs, clock errors, named CSID, 4 Titan 480 and 5 Titan 580 windows and parent errors OK')
