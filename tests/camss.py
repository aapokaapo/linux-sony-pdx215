# SPDX-License-Identifier: GPL-2.0-only
"""Run the CAMSS register mapping helper against full and Lite VFE layouts."""
from pathlib import Path
import re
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

table = added[added.index('#define SM8350_CSIPHY'):added.index('#undef SM8350_CSIPHY')]
stub = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#define __maybe_unused
static int csiphy_ops_sm8350, csiphy_formats_sdm845;
#define __iomem
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)
struct camss { void *base[5]; };
struct parent_dev_ops { void *(*get_base_address)(struct camss *, int); };
struct csid_subdev_resources {
    const struct parent_dev_ops *parent_dev_ops;
    unsigned vfe_offset;
};
struct camss_subdev_resources {
    const char *reg[1];
    struct csid_subdev_resources csid;
    struct { const char *supply; int init_load_uA; } regulators[2];
    const char *clock[2], *interrupt[1];
    unsigned clock_rate[2][1];
    struct { int id; int *hw_ops, *formats; } csiphy;
};
struct csid_device {
    struct camss *camss;
    const struct csid_subdev_resources *res;
    int index;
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
'''
test = r'''
int main(void)
{
    static unsigned char windows[5][0xd000];
    struct camss cam = {0};
    struct parent_dev_ops ops = {parent};
    struct camss_subdev_resources res = {.reg={"csid0"}, .csid={&ops, 0}};
    struct platform_device dev = {windows[0]};
    struct csid_device c = {&cam, &res.csid, 0};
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

    assert(csid_map_registers(&c, &dev, &res) == windows[0]);
    dev.named = ERR_PTR(-EBUSY);
    assert(csid_map_registers(&c, &dev, &res) == ERR_PTR(-EBUSY));
    assert(!parent_calls);
    for (int soc = 0; soc < 2; soc++) {
        for (int i = 0; i < full[soc] + 2; i++) {
            c.index = i;
            cam.base[i] = windows[i];
            res.csid.vfe_offset = i < full[soc] ? 0x1200 : 0x200;
            assert(csid_map_registers(&c, &dev, &res) ==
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
    exe = Path(tmp) / 'camss'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=stub + table + helper + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS: six SM8350 PHY descriptors, named CSID, 4 Titan 480 and 5 Titan 580 windows and parent errors OK')
