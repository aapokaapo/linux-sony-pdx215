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

stub = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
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
    struct camss_subdev_resources res = {{"csid0"}, {&ops, 0}};
    struct platform_device dev = {windows[0]};
    struct csid_device c = {&cam, &res.csid, 0};
    const int full[] = {2, 3};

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
                   input=stub + helper + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS: named CSID, 4 Titan 480 and 5 Titan 580 windows and parent errors OK')
