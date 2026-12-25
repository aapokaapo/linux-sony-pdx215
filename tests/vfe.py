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
#include <errno.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define BIT(i) (1U << (i))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define VFE_OUTPUT_OFF 0
#define VFE_LINE_NONE NONE
#define lockdep_assert_held(l) assert(locked)
#define to_vfe(line) ((line)->owner)
#define VFE_OUTPUT_RESERVED 1
#define VFE_OUTPUT_ON 2
#define vfe_is_lite(v) ((v)->res->line_num == 4)
#define writel(x,p) (*(u32 *)(p) = (x))
#define writel_relaxed writel
#define readl_relaxed(p) (*(u32 *)(p))
#define dev_err_ratelimited(...) ((void)0)
#define ktime_get_ns() 42
#define atomic_read(x) (*(x))
#define vfe_buf_get_pending(x) take_pending()
#define vb2_buffer_done(b,s) do { assert(!locked); completed++; } while (0)
enum vfe_line_id { NONE = -1, RDI0, RDI1, RDI2, RDI3 };
struct camss_buffer {
    struct { struct { u64 timestamp; } vb2_buf; unsigned sequence; } vb;
    u32 addr[1];
};
struct vfe_output {
    int state, sequence, wm_idx[1], wm_num;
    struct camss_buffer *buf[2];
    struct { int active_num; } gen2;
};
struct v4l2_pix_format_mplane {
    struct { u32 bytesperline; } plane_fmt[1];
    u32 height;
};
struct vfe_line {
    struct vfe_output output;
    int *sof_seq, id;
    struct vfe_device *owner;
    struct { struct { struct { struct v4l2_pix_format_mplane pix_mp; } fmt; } active_fmt; } video_out;
};
struct vfe_device;
struct vfe_hw_ops {
    void (*vfe_wm_stop)(struct vfe_device *, u8);
    void (*vfe_wm_update)(struct vfe_device *, u8, u32, struct vfe_line *);
    void (*addr_update)(struct vfe_device *, int);
    void (*reg_update)(struct vfe_device *, int);
};
struct resources { int line_num; struct vfe_hw_ops *hw_ops; u32 rdi_epoch[4]; };
struct vfe_device {
    struct resources *res;
    unsigned char *base;
    struct vfe_line line[4];
    enum vfe_line_id wm_output_map[7];
    int stream_count;
    u32 reg_update;
};
static unsigned completed, updates, resets, locked, calls;
static int detach = -1;
static struct camss_buffer *pending;
static struct camss_buffer *take_pending(void)
{
    assert(locked);
    struct camss_buffer *buf = pending;
    pending = NULL;
    return buf;
}
static void trigger(struct vfe_device *vfe, int id)
{
    assert(locked && id >= 0 && id < vfe->res->line_num);
    updates |= BIT(id);
}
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
    struct vfe_hw_ops ops = {.vfe_wm_stop = vfe_wm_stop, .vfe_wm_update = vfe_wm_update,
                             .reg_update = trigger};
    struct resources res = {count, &ops};
    struct vfe_device dev = {.res = &res, .base = (void *)mmio};
    struct vfe_device *vfe = &dev;
    struct camss_buffer buffers[4] = {0};
    const int lite = count == 4;
    const unsigned bus = lite ? 0x1a00 : 0xaa00;
    const unsigned rup = lite ? 0 : 3, done = lite ? 4 : 17;
    const unsigned valid = BIT(count) - 1;

    vfe_global_reset(vfe);
    assert(mmio[(lite ? 0x0c : 0x1c)/4] == (lite ? 2 : 1));
    assert(mmio[(lite ? 0x28 : 0x3c)/4] == (lite ? BIT(17) : BIT(0)));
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

    /* Exercise two active slots, a replacement, and stop with data in flight. */
    for (int i = 0; i < count; i++) {
        struct vfe_line *line = &dev.line[i];
        struct vfe_output *out = &line->output;
        struct camss_buffer frames[3] = {0};
        unsigned base = (lite ? 0x1c00 : 0xc300) + 0x100 * i;
        line->owner = vfe;
        line->id = i;
        line->video_out.active_fmt.fmt.pix_mp.height = 1080;
        line->video_out.active_fmt.fmt.pix_mp.plane_fmt[0].bytesperline = 2400;
        const unsigned epoch = 0x9a70 + i * 0x200;
        mmio[0] = mmio[0x2c/4] = mmio[epoch/4] = UINT32_MAX;
        /* Existing 480 resources omit the optional epoch register. */
        vfe_wm_start(vfe, i, line);
        assert(mmio[epoch/4] == UINT32_MAX);
        if (!lite)
            res.rdi_epoch[i] = epoch;
        vfe_wm_start(vfe, i, line);
        assert(mmio[epoch/4] == (lite ? UINT32_MAX : 0));
        assert(mmio[0] == UINT32_MAX && mmio[0x2c/4] == UINT32_MAX);
        assert(mmio[base/4] == 0x10001 && mmio[(base+8)/4] == 2592000);
        assert(mmio[(base+0x14)/4] == 2400);
        out->wm_num = 1;
        out->wm_idx[0] = i;
        out->sequence = 0;
        out->buf[0] = frames;
        out->buf[1] = frames+1;
        out->gen2.active_num = 2;
        frames[2].addr[0] = 0x400000 + i*0x300000;
        pending = frames+2;
        updates = completed = 0;
        vfe_buf_done(vfe, i);
        assert(!pending && completed==1 && updates==BIT(i));
        assert(mmio[(base+4)/4]==frames[2].addr[0]);
        assert(out->buf[0]==frames+1 && out->buf[1]==frames+2 && out->gen2.active_num==2);
        vfe_buf_done(vfe, i);
        assert(completed==2 && frames[1].vb.sequence==1 && out->gen2.active_num==1);
        assert(out->buf[0]==frames+2 && !out->buf[1]);
        /* Stop before update acknowledgement. Only the peer may replay. */
        int peer = (i + 1) % count;
        unsigned cmd = (lite ? 0x20 : 0x34) / 4;
        unsigned shift = lite ? 0 : 1;
        dev.reg_update = 0;
        vfe_reg_update(vfe, i);
        vfe_reg_update(vfe, peer);
        assert(mmio[cmd] == ((BIT(i) | BIT(peer)) << shift));
        calls = 0;
        vfe_disable_output(line);
        vfe_reg_update(vfe, peer);
        assert(mmio[cmd] == BIT(peer + shift));
        assert(calls==1 && !locked && !mmio[base/4]);
        assert(dev.wm_output_map[i]==NONE && !out->state && !out->gen2.active_num);
        vfe_buf_done(vfe, i);
        dev.wm_output_map[i] = i;
        out->state = VFE_OUTPUT_RESERVED;
        vfe_buf_done(vfe, i);
        out->state = VFE_OUTPUT_ON;
        vfe_buf_done(vfe, i);
        assert(completed==2 && !out->gen2.active_num && out->buf[0]==frames+2);
        out->buf[0] = NULL;
    }
    completed = 0;
    /* A line may be released while the interrupt waits for output_lock. */
    dev.line[0].output.buf[0] = &buffers[0];
    dev.line[0].output.gen2.active_num = 1;
    detach = 0;
    vfe_buf_done(vfe, 0);
    detach = -1;
    vfe_buf_done(vfe, -1);
    vfe_buf_done(vfe, 7);
    dev.wm_output_map[0] = count;
    vfe_buf_done(vfe, 0);
    assert(!locked && !completed && dev.line[0].output.buf[0]);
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
    assert 'vfe_put_output(line)' not in function(core, 'int vfe_disable(')
    code = '\n'.join((stub, irq[irq.index('#define VFE_GLOBAL_RESET_CMD'):irq.index('static void vfe_global_reset')],
                      function(irq, 'static void vfe_global_reset('),
                      function(irq, 'static void vfe_reg_update('),
                      function(irq, 'static void vfe_wm_start('),
                      function(irq, 'static void vfe_wm_stop('),
                      function(irq, 'static void vfe_wm_update('),
                      function(core, 'int vfe_release_wm('),
                      function(core, 'static void vfe_release_output_locked('),
                      function(core, 'static void vfe_disable_output('),
                      function(core, 'void vfe_buf_done('),
                      function(irq, 'static void vfe_enable_irq('),
                      function(irq, 'static irqreturn_t vfe_isr('), test))
    exe = work / 'vfe'
    subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print('CAMSS VFE: reset, RDI epoch, pending update isolation, 7 WM addresses, 24 full/Lite masks, frame stride, refill, atomic stop and late IRQs OK')
