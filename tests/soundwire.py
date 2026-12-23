# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched Qualcomm SoundWire port allocator with two mock buses."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()
driver = source / "drivers/soundwire/qcom.c"
patch = root / "patches/sound/soundwire.patch"

stub = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#define SDW_MAX_PORTS 15
#define SDW_VALID_PORT_RANGE(n) ((n) < SDW_MAX_PORTS && (n) >= 1)
#define list_for_each_entry(p, head, node) for (p = *(head); p; p = p->next)
#define dev_err(...) ((void)0)
#define mutex_lock(p) ((void)(p))
#define mutex_unlock(p) ((void)(p))
#define guard(x) (void)
#define __free(x)
#define kzalloc_objs(obj, count) ((count) ? storage : NULL)
#define clear_bit(n, p) (*(p) &= ~(1UL << (n)))
#define __set_bit(n, p) (*(p) |= 1UL << (n))
#define params_rate(p) ((p)->rate)
enum { SNDRV_PCM_STREAM_CAPTURE = 1, SDW_DATA_DIR_TX, SDW_DATA_DIR_RX };

struct sdw_bus { int id; };
struct sdw_port_config { unsigned num, ch_mask; };
struct sdw_stream_config { int direction, ch_count, frame_rate, type, bps; };
struct snd_pcm_hw_params { int rate; };
struct sdw_slave { unsigned m_port_map[SDW_MAX_PORTS]; };
struct sdw_port_runtime { unsigned num, ch_mask; struct sdw_port_runtime *next; };
struct sdw_slave_runtime {
    struct sdw_slave *slave;
    struct sdw_port_runtime *port_list;
    struct sdw_slave_runtime *next;
};
struct sdw_master_runtime {
    struct sdw_bus *bus;
    struct sdw_port_runtime *port_list;
    struct sdw_slave_runtime *slave_rt_list;
    struct sdw_master_runtime *next;
};
struct sdw_stream_runtime { int type; struct sdw_master_runtime *master_list; };
struct qcom_swrm_ctrl { struct sdw_bus bus; int nports, port_lock; unsigned long port_mask; };
static struct sdw_port_config storage[6];
static int result, calls;
static unsigned count;

static unsigned find_first_zero_bit(unsigned long *p, unsigned limit)
{
    unsigned i = 0;
    while (i < limit && (*p & (1UL << i))) i++;
    return i;
}

static int test_and_set_bit(unsigned n, unsigned long *p)
{
    assert(n >= 1 && n <= 6);
    int old = !!(*p & (1UL << n));
    __set_bit(n, p);
    return old;
}

static int sdw_stream_add_master(struct sdw_bus *bus, struct sdw_stream_config *cfg,
                                 struct sdw_port_config *ports, unsigned n,
                                 struct sdw_stream_runtime *stream)
{
    assert(bus->id == 1 && cfg->type == stream->type && cfg->frame_rate == 48000);
    assert(cfg->direction == SDW_DATA_DIR_TX && cfg->bps == 1 && cfg->ch_count == 1);
    assert(ports == storage && n > 0 && n <= 6);
    calls++;
    count = n;
    return result;
}
"""

exercise = r"""
int main(void)
{
    struct qcom_swrm_ctrl ctrl = { .bus.id = 1, .nports = 6, .port_mask = 1 };
    struct snd_pcm_hw_params params = { 48000 };
    struct sdw_bus other_bus = { 2 };
    struct sdw_port_runtime local = { 6, 1, NULL }, remote = { 2, 1, NULL };
    struct sdw_port_runtime ports[7] = { { 1, 3, NULL } };
    struct sdw_slave slave = { .m_port_map[1] = 6 };
    struct sdw_slave_runtime s = { &slave, ports, NULL };
    struct sdw_master_runtime other = { &other_bus, &remote, &s, NULL };
    struct sdw_master_runtime master = { &ctrl.bus, &local, &s, &other };
    struct sdw_stream_runtime stream = { 7, &master };
#define allocate() qcom_swrm_stream_alloc_ports(&ctrl, &stream, &params, SNDRV_PCM_STREAM_CAPTURE)

    /* Explicit and automatic selection both include the final one-based port. */
    assert(allocate() == 0 && count == 1 && ctrl.port_mask == 0x41);
    assert(storage[0].num == 6 && storage[0].ch_mask == 3);
    ctrl.port_mask |= 1UL << 2;
    qcom_swrm_stream_free_ports(&ctrl, &stream);
    assert(ctrl.port_mask == 5);
    ctrl.port_mask = 0x3f;
    slave.m_port_map[1] = 0;
    assert(allocate() == 0 && storage[0].num == 6 && ctrl.port_mask == 0x7f);
    assert(allocate() == -EBUSY && ctrl.port_mask == 0x7f && calls == 2);

    /* A mapped port already owned by another stream survives both failures. */
    ctrl.port_mask = 5;
    slave.m_port_map[1] = 2;
    ports[0].next = &ports[1];
    ports[1].num = 2;
    result = -ENOMEM;
    assert(allocate() == -ENOMEM && count == 2 && ctrl.port_mask == 5);
    result = 0;
    ports[1].next = &ports[2];
    ports[2].num = SDW_MAX_PORTS;
    assert(allocate() == -EINVAL && ctrl.port_mask == 5);
    ports[2].num = 0;
    assert(allocate() == -EINVAL && ctrl.port_mask == 5);
    ports[2].num = 3;
    slave.m_port_map[3] = UINT_MAX;
    assert(allocate() == -EBUSY && ctrl.port_mask == 5 && calls == 3);
    slave.m_port_map[3] = 6;
    assert(allocate() == 0 && count == 3 && ctrl.port_mask == 0x47);

    /* Seven explicit mappings must never overflow the six-element array. */
    ctrl.port_mask = 1;
    for (unsigned i = 0; i < 7; i++) {
        ports[i].num = i + 1;
        ports[i].next = i == 6 ? NULL : &ports[i+1];
        slave.m_port_map[i+1] = i % 6 + 1;
    }
    assert(allocate() == -EBUSY && ctrl.port_mask == 1 && calls == 4);
    ports[5].next = NULL;
    assert(allocate() == 0 && count == 6 && ctrl.port_mask == 0x7f);
    puts("SoundWire: last port, bounds, rollback, retry and bus isolation OK");
}
"""

with tempfile.TemporaryDirectory() as tmp:
    code = subprocess.check_output(
        ["patch", "--silent", "--fuzz=0", "-o", "-", driver, patch], cwd=tmp, text=True)
    start = code.index("static void qcom_swrm_stream_free_ports(")
    callbacks = code[start:code.index("static int qcom_swrm_hw_params(", start)]
    binary = Path(tmp) / "soundwire"
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Werror",
                    "-x", "c", "-", "-o", binary],
                   input=stub + callbacks + exercise, text=True, check=True)
    subprocess.run([binary], check=True)
