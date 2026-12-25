# SPDX-License-Identifier: GPL-2.0-only
"""Run the CAMSS settle calculation and stream-on path with simulated clocks."""
from pathlib import Path
import os
import re
import runpy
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
group_stub = r'''
#include <stdint.h>
#include <stdbool.h>
#include <pthread.h>
#include <assert.h>
#include <stdio.h>
#include <errno.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define __iomem
#define ARRAY_SIZE(x) (sizeof(x)/sizeof(x[0]))
#define BIT(i) (1UL << (i))
static void unlock(pthread_mutex_t **lock) { assert(!pthread_mutex_unlock(*lock)); }
#define guard(type) LOCK
#define LOCK(ptr) pthread_mutex_t *held __attribute__((cleanup(unlock))) = (ptr); \
                  assert(!pthread_mutex_lock(held))
#define usleep_range(a,b) assert((a)==2 && (b)==7)
struct camss_clock { unsigned *clk; unsigned freq[1], nfreqs; };
struct csiphy_lane { int pos, pol; };
struct csiphy_lanes_cfg { int num_data; struct csiphy_lane *data; struct csiphy_lane clk; };
struct bus { struct csiphy_lanes_cfg lane_cfg; };
struct csiphy_config { struct bus *csi2; int combo_mode; };
static int csiphy_ops_sm8350;
struct resources { int csiphy_num; int *hw_ops; };
struct csiphy_device {
    struct camss *camss;
    struct resources *res;
    void *base;
    unsigned *timer_clk;
    int id, irq, nclocks, num_supplies, supplies, rate_set[2];
    struct camss_clock clock[2];
    struct csiphy_config cfg;
};
struct camss {
    struct resources *res;
    struct csiphy_device *csiphy;
    int dev, phy_streaming, phy_powered, phy_supplied;
    pthread_mutex_t phy_lock;
};
static int pm, rails, clocks, irq, step, fail, writes, show, bad_link;
static int fault(void) { return ++step == fail; }
static int resume(void) { if (fault()) return -EIO; pm++; return 0; }
#define pm_runtime_resume_and_get(d) resume()
#define pm_runtime_put_sync(d) assert(--pm==0)
#define regulator_bulk_enable(n,s) (fault() ? -EIO : (++rails,0))
static int release_error;
static int release(void) {
    if (release_error) return -EIO;
    assert(--rails>=0);
    return 0;
}
#define regulator_bulk_disable(n,s) release()
#define camss_enable_clocks(n,c,d) (fault() ? -EIO : (++clocks,0))
#define camss_disable_clocks(n,c) do { (void)(c); assert(--clocks>=0); } while(0)
#define clk_set_rate(c,r) (fault() ? -EIO : (*(c)=(r),0))
#define clk_get_rate(c) (fault() ? 0 : *(c))
#define enable_irq(i) do { assert(!(irq & BIT(i))); irq |= BIT(i); } while(0)
#define disable_irq(i) do { assert(irq & BIT(i)); irq &= ~BIT(i); } while(0)
static unsigned char banks[6][4096];
static void writel(unsigned value, void *addr)
{
    uintptr_t off = (uintptr_t)addr - (uintptr_t)banks;
    assert(pm==1 && rails>0 && rails<=6 && clocks==6 && off<sizeof(banks) && !(off%4));
    writes++;
    if (show) printf("%lu %lu %u\n", (unsigned long)(off/4096),
                     (unsigned long)(off%4096), value);
}
'''
group_test = r'''
static void *cycle(void *arg)
{
    struct csiphy_device *phy = arg;
    for (int i=0; i<100; i++) {
        assert(!sm8350_power(phy, true));
        assert(!sm8350_stream(phy, true));
        assert(!sm8350_stream(phy, false));
        assert(!sm8350_power(phy, false));
    }
    return NULL;
}
int main(void)
{
    struct csiphy_device phy[6] = {0};
    struct resources res = {6, &csiphy_ops_sm8350};
    struct camss cam = {&res, phy, .phy_lock = PTHREAD_MUTEX_INITIALIZER};
    unsigned rates[6][2];
    struct csiphy_lane data[4] = {{0}, {1}, {2}, {3}};
    struct bus bus = {{4, data}};
    for (int i=0; i<6; i++) {
        struct csiphy_device *p = &phy[i];
        p->base = banks[i];
        p->camss = &cam;
        p->id = p->irq = i;
        p->res = &res;
        p->num_supplies = p->nclocks = 2;
        p->cfg.csi2 = &bus;
        p->timer_clk = &rates[i][0];
        for (int j=0; j<2; j++) {
            p->rate_set[j] = 1;
            p->clock[j] = (struct camss_clock){&rates[i][j], {300000000+j*100000000}, 1};
        }
    }
    assert(sm8350_stream(phy, true)==-EPIPE);
    for (fail=1; fail<=32; fail++) {
        step = 0;
        assert(sm8350_power(phy, true)<0);
        assert(step==fail && !pm && !clocks && !rails && !cam.phy_powered && !writes);
    }
    fail = 0;
    phy[5].clock[1].nfreqs = 0;
    assert(sm8350_power(phy, true)==-EINVAL && !pm && !rails && !clocks);
    phy[5].clock[1].nfreqs = 1;
    assert(!sm8350_power(phy, true));
    assert(!sm8350_power(phy, true));
    assert(rails==1 && cam.phy_supplied==1);
    release_error = 1;
    assert(sm8350_power(phy, false)==-EIO && !pm && !clocks && rails==1);
    assert(sm8350_power(phy, true)==-EIO && rails==1 && !pm);
    release_error = 0;
    assert(!sm8350_power(phy, true) && rails==1);
    bad_link = 1;
    assert(sm8350_stream(phy, true)==-EINVAL && !cam.phy_streaming && !writes);
    bad_link = 0;
    data[2].pos = 1;
    assert(sm8350_stream(phy, true)==-EINVAL && !writes);
    data[2].pos = 2;
    show = 1;
    assert(!sm8350_stream(phy, true));
    assert(!sm8350_stream(phy, true));
    show = 0;
    assert(writes==101 && irq==1);
    fail = step+1;
    assert(sm8350_power(phy+4, true)==-EIO && rails==1 && irq==1 && clocks==6);
    fail = 0;
    assert(!sm8350_power(phy+4, true) && rails==2 && cam.phy_supplied==17);
    bus.lane_cfg.num_data = 2;
    assert(!sm8350_stream(phy+4, true));
    assert(writes==190 && irq==17);
    assert(!sm8350_power(phy, false));
    assert(writes==204 && irq==16 && pm && rails==1 && clocks==6);
    assert(!sm8350_stream(phy+4, false));
    assert(!sm8350_stream(phy+4, false));
    assert(writes==230 && !irq && !cam.phy_streaming);
    assert(!sm8350_power(phy+4, false));
    assert(!pm && !rails && !clocks && !cam.phy_powered);
    pthread_t workers[6];
    for (int i=0; i<6; i++)
        assert(!pthread_create(&workers[i], NULL, cycle, &phy[i]));
    for (int i=0; i<6; i++)
        assert(!pthread_join(workers[i], NULL));
    assert(!pm && !rails && !clocks && !cam.phy_powered && !cam.phy_streaming && !irq);
    assert(!pthread_mutex_destroy(&cam.phy_lock));
}
'''

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for name in ('camss.h', 'camss-csiphy.c', 'camss-csiphy.h', 'camss-csiphy-2ph-1-0.c',
                 'camss-csiphy-3ph-1-0.c'):
        shutil.copyfile(camss / name, work / name)
    subprocess.run(['git', 'apply', '-p6', patch], cwd=work, check=True)
    core = (work / 'camss-csiphy.c').read_text()
    params = []
    for ph in (2, 3):
        data = (work / f'camss-csiphy-{ph}ph-1-0.c').read_text()
        fields = re.findall(r'\.settle_(?:ns|ui|offset) = \d+,', data)
        assert len(fields) == (3 if ph == 2 else 6)
        fields = fields[:3]
        params.append('{' + ''.join(fields) + '.get_lane_mask=mask,.lanes_enable=enable}')
    code = stub + 'static const struct csiphy_hw_ops ops[]={' + ','.join(params) + '};\n'
    code += core[core.index('static int csiphy_settle_count('):
                 core.index('\n}', core.index('static int csiphy_stream_on_legacy(')) + 2]
    exe = work / 'csiphy'
    subprocess.run(['cc', '-pthread', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code + test, text=True, check=True)
    subprocess.run([exe], check=True)
    lanes = (work / 'camss-csiphy-3ph-1-0.c').read_text()
    group = group_stub + lanes[lanes.index('static void sm8350_reset('):
                               lanes.index('const struct csiphy_hw_ops csiphy_ops_sm8350')]
    group += r'''
static int csiphy_stream_on_legacy(struct csiphy_device *phy)
{
    if (bad_link) return -EINVAL;
    sm8350_lanes_enable(phy, &phy->cfg, 34, 0);
    return 0;
}
#define csiphy_stream_off_legacy(p) sm8350_lanes_disable(p, &(p)->cfg)
'''
    start = core.index('#define SM8350_PHYS')
    group += core[start:core.index('\n}', core.index('static int sm8350_stream(', start)) + 2]
    subprocess.run(['cc', '-pthread', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=group + group_test, text=True, check=True)
    trace = subprocess.check_output([exe], text=True)
    script = root / 'scripts/check-camera.py'
    reference = runpy.run_path(str(script if script.exists() else repo / 'tools/check-camera.py'))
    expected = [(0, 0x800, 1), (0, 0x800, 0)]
    expected.extend((0, offset, value) for offset, value, _ in
                    reference['receiver_writes'](False, range(4), 34, 875000000))
    expected.extend(reference['shared_writes'](set(), 0, True))
    assert [tuple(map(int, row.split())) for row in trace.splitlines()] == expected
print('SM8350 D-PHY: register order, 32 startup faults, supply retries and overlapping streams OK')
print('CAMSS CSIPHY: 250000 timing cases and stream-on error handling OK')
