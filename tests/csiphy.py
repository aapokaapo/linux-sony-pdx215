# SPDX-License-Identifier: GPL-2.0-only
"""Run the CAMSS settle calculation and stream-on path with simulated clocks."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
repo = root if (root / 'kernel.version').exists() else root.parent
src = Path(os.environ.get('LINUX_SRC', repo / 'linux-next'))
camss = src / 'drivers/media/platform/qcom/camss'
patch, = (root / 'patches').rglob('csiphy.patch')

stub = r'''
#include <stdint.h>
#include <errno.h>
#include <assert.h>
typedef uint8_t u8;
typedef uint64_t u64;
typedef int64_t s64;
#define U8_MAX UINT8_MAX
#define PSEC_PER_SEC 1000000000000ULL
#define div64_u64(a,b) ((a)/(b))
#define dev_err(...) ((void)0)
#define csiphy_get_bpp(...) 10
#define camss_get_link_freq(entity,bpp,lanes) ((void)(bpp),(void)(lanes),freq)
#define clk_get_rate(clk) (*(clk))
#define readl_relaxed(p) (*(p))
#define writel_relaxed(v,p) (*(p) = (v), writes++)
#define wmb() ((void)0)
struct csiphy_device;
struct lane_cfg { u8 num_data; };
struct bus { struct lane_cfg lane_cfg; };
struct csiphy_config { struct bus *csi2; int combo_mode, csid_id; };
struct csiphy_hw_ops {
    u8 settle_ns, settle_ui, settle_offset;
    u8 (*get_lane_mask)(struct lane_cfg *);
    void (*lanes_enable)(struct csiphy_device *, struct csiphy_config *, u8, u8);
};
struct resources { const struct csiphy_hw_ops *hw_ops; };
struct csiphy_device {
    struct csiphy_config cfg;
    struct resources *res;
    unsigned long *timer_clk;
    unsigned *base_clk_mux;
};
static s64 freq;
static int writes, count;
static u8 mask(struct lane_cfg *cfg) { return cfg->num_data; }
static void enable(struct csiphy_device *d, struct csiphy_config *c, u8 n, u8 m)
{
    assert(c == &d->cfg && m == 4);
    count = n;
    writes++;
}
'''
test = r'''
int main(void)
{
    unsigned long timer = 300000000;
    unsigned mux = 0;
    struct bus bus = {{4}};
    struct resources res = {&ops[1]};
    struct csiphy_device d = {{&bus, 0, 1}, &res, &timer, &mux};
    freq = 400000000;
    assert(!csiphy_stream_on_legacy(&d) && count == 21 && writes == 2);
    timer = 400000000;
    assert(!csiphy_stream_on_legacy(&d) && count == 31 && writes == 4);
    timer = 0;
    assert(csiphy_stream_on_legacy(&d) == -EINVAL);
    timer = 19200000;
    assert(csiphy_stream_on_legacy(&d) == -ERANGE);
    timer = 300000000;
    freq = 0;
    assert(csiphy_stream_on_legacy(&d) == -EINVAL);
    freq = 1;
    assert(csiphy_stream_on_legacy(&d) == -ERANGE);
    assert(writes == 4);

    for (int i = 0; i < 2; i++) {
        for (long mhz = 1; mhz <= 2500; mhz++) {
            long ui = 500000 / mhz;
            long settle = 85000 + 6 * ui;
            if (!i)
                settle = (settle + 145000 + 10 * ui) / 2;
            for (long rate = 10; rate <= 500; rate += 10) {
                long n = settle / (1000000 / rate) - (i ? 6 : 1);
                int expected = n < 0 || n > 255 ? -ERANGE : (int)n;
                assert(csiphy_settle_count(&ops[i], mhz * 1000000LL,
                                            rate * 1000000) == expected);
            }
        }
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for name in ('camss-csiphy.c', 'camss-csiphy.h', 'camss-csiphy-2ph-1-0.c',
                 'camss-csiphy-3ph-1-0.c'):
        shutil.copyfile(camss / name, work / name)
    subprocess.run(['git', 'apply', '-p6', patch], cwd=work, check=True)
    core = (work / 'camss-csiphy.c').read_text()
    params = []
    for ph in (2, 3):
        data = (work / f'camss-csiphy-{ph}ph-1-0.c').read_text()
        fields = re.findall(r'\.settle_(?:ns|ui|offset) = \d+,', data)
        assert len(fields) == 3
        params.append('{' + ''.join(fields) + '.get_lane_mask=mask,.lanes_enable=enable}')
    code = stub + 'static const struct csiphy_hw_ops ops[]={' + ','.join(params) + '};\n'
    code += core[core.index('static int csiphy_settle_count('):
                 core.index('\n}', core.index('static int csiphy_stream_on_legacy(')) + 2]
    exe = work / 'csiphy'
    subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS CSIPHY: 250000 timing cases and stream-on error handling OK')
