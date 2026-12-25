# SPDX-License-Identifier: GPL-2.0-only
"""Exercise patched CAMSS IRQ handlers using RAM instead of camera MMIO."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
repo = root if (root / 'kernel.version').exists() else root.parent
src = Path(os.environ.get('LINUX_SRC', repo / 'linux-next'))
patch, = (root / 'patches').rglob('vfe.patch')


def function(text, signature):
    start = text.index(signature)
    return text[start:text.index('\n}', start) + 2]


stub = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define BIT(i) (1U << (i))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define VFE_OUTPUT_RESERVED 1
#define VFE_OUTPUT_ON 2
#define vfe_is_lite(v) ((v)->res->line_num == 4)
#define writel(x,p) (*(u32 *)(p) = (x))
#define writel_relaxed writel
#define readl_relaxed(p) (*(u32 *)(p))
#define dev_err_ratelimited(...) ((void)0)
#define ktime_get_ns() 42
#define atomic_read(x) (*(x))
#define vfe_buf_get_pending(x) NULL
#define vb2_buffer_done(b,s) do { assert(!locked); completed++; } while (0)
enum vfe_line_id { NONE = -1, RDI0, RDI1, RDI2, RDI3 };
struct camss_buffer {
    struct { struct { u64 timestamp; } vb2_buf; unsigned sequence; } vb;
    u32 addr[1];
};
struct vfe_output {
    int state, sequence, wm_idx[1];
    struct camss_buffer *buf[2];
    struct { int active_num; } gen2;
};
struct vfe_line { struct vfe_output output; int *sof_seq, id; };
struct vfe_device;
struct vfe_hw_ops {
    void (*vfe_wm_update)(struct vfe_device *, int, u32, struct vfe_line *);
    void (*addr_update)(struct vfe_device *, int);
    void (*reg_update)(struct vfe_device *, int);
};
struct resources { int line_num; struct vfe_hw_ops *hw_ops; };
struct vfe_device {
    struct resources *res;
    unsigned char *base;
    struct vfe_line line[4];
    enum vfe_line_id wm_output_map[7];
    int stream_count;
};
static unsigned completed, updates, resets, locked, calls;
static int detach = -1;
#define spin_lock_irqsave(l,f) do { assert(!locked); locked = 1; calls++; (f) = 0; \
    if (detach >= 0) vfe->wm_output_map[detach] = NONE; } while (0)
#define spin_unlock_irqrestore(l,f) do { assert(locked && !(f)); locked = 0; } while (0)
#define vfe_isr_reset_ack(v) (resets++)
#define vfe_isr_reg_update(v,i) (updates |= BIT(i))
'''
test = r'''
static void check(int count)
{
    u32 mmio[0xd000 / 4] = {0};
    struct resources res = {count, NULL};
    struct vfe_device dev = {.res = &res, .base = (void *)mmio};
    struct vfe_device *vfe = &dev;
    struct camss_buffer buffers[4] = {0};
    const int lite = count == 4;
    const unsigned bus = lite ? 0x1a00 : 0xaa00;
    const unsigned rup = lite ? 0 : 3, done = lite ? 4 : 17;
    const unsigned valid = BIT(count) - 1;

    for (unsigned active = 0; active <= valid; active++) {
        for (int i = 0; i < 4; i++)
            dev.line[i].output.state = active & BIT(i) ? VFE_OUTPUT_ON : 0;
        if (!lite)
            dev.line[3].output.state = VFE_OUTPUT_RESERVED;
        vfe_enable_irq(vfe);
        assert(mmio[(bus + 0x18)/4] == ((active << rup) | (active << done)));
    }

    for (int i = 0; i < count; i++) {
        unsigned addr = (lite ? 0x1c04 : 0xc304) + 0x100 * i;
        vfe_wm_update(vfe, i, 0x1000U << i, &dev.line[i]);
        assert(mmio[addr / 4] == (0x1000U << i));
        dev.wm_output_map[i] = i;
        dev.line[i].output.buf[0] = &buffers[i];
        dev.line[i].output.gen2.active_num = 1;
    }
    completed = updates = resets = calls = 0;
    mmio[(lite ? 0x40 : 0x54)/4] = lite ? BIT(4) | BIT(17) : BIT(7) | BIT(0);
    mmio[(bus + 0x28)/4] = UINT32_MAX;
    assert(vfe_isr(0, vfe) == IRQ_HANDLED);
    assert(calls == (unsigned)count);
    assert(updates == valid && completed == (unsigned)count && resets == 1);
    assert(mmio[(bus + 0x20)/4] == UINT32_MAX);
    assert(mmio[(bus + 0x30)/4] == 1);
    for (int i = 0; i < count; i++)
        assert(buffers[i].vb.vb2_buf.timestamp == 42);

    /* A line may be released while the interrupt waits for output_lock. */
    dev.line[0].output.buf[0] = &buffers[0];
    detach = 0;
    vfe_buf_done(vfe, 0);
    detach = -1;
    vfe_buf_done(vfe, -1);
    vfe_buf_done(vfe, 7);
    dev.wm_output_map[0] = count;
    vfe_buf_done(vfe, 0);
    assert(!locked && completed == (unsigned)count && dev.line[0].output.buf[0]);
}
int main(void) { check(3); check(4); }
'''
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for name in ('camss-vfe-480.c', 'camss-vfe.c'):
        shutil.copyfile(src / 'drivers/media/platform/qcom/camss' / name, work / name)
    subprocess.run(['git', 'apply', '-p6', patch], cwd=work, check=True)
    irq = (work / 'camss-vfe-480.c').read_text()
    core = (work / 'camss-vfe.c').read_text()
    code = '\n'.join((stub, irq[irq.index('#define VFE_IRQ_CMD'):irq.index('static void vfe_global_reset')],
                      function(irq, 'static void vfe_wm_update('),
                      function(core, 'void vfe_buf_done('),
                      function(irq, 'static void vfe_enable_irq('),
                      function(irq, 'static irqreturn_t vfe_isr('), test))
    exe = work / 'vfe'
    subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS VFE: 7 WM addresses, 24 full/Lite masks, reset, completions and late IRQs OK')
