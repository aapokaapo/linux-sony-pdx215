# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched CS35L41 shared IRQ handler against a failing register bus."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = Path(os.environ.get("LINUX_SRC", root / "linux-next")).resolve()
patch = root / "patches/sound/cs35l41.patch"

stub = r"""
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
typedef unsigned u32;
typedef int irqreturn_t;
enum { IRQ_NONE, IRQ_HANDLED };
enum { CS35L41_SHD_BOOST_PASS = 1, CS35L41_SHD_BOOST_ACTV };
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define READ_ONCE(a) (a)
#define DEFINE_MUTEX(n) int n
#define mutex_lock(p) assert(!(*(p))++)
#define mutex_unlock(p) assert((*(p))-- == 1)
#define mod_delayed_work(q,w,d) (*(w) = (d))
#define WRITE_ONCE(a,b) ((a) = (b))
#define dev_crit_ratelimited(...) ((void)0)
#define dev_err_ratelimited(...) (++errors)
#define dev_err(...) assert(0)
#define dev_dbg(...) ((void)0)
struct cs35l41_private {
    struct { bool fixed_firmware; } dsp;
    struct { int bst_type; } hw_cfg;
    bool pdx_blocked;
    unsigned *pdx_urgent;
};
static unsigned fail, reads, writes, puts_pm, releases, errors, fault, mask;
static bool active;
static int resume(void) {
    assert(!active);
    if (!fail) return -EIO;
    active = true;
    return 0;
}
#define pm_runtime_resume_and_get(d) resume()
#define pm_runtime_put_autosuspend(d) do { assert(active); active = false; puts_pm++; } while (0)
#define cs35l41_error_release(c,e,b) (++releases)
#define cs35l41_boost_enable(c,e) assert(0)
#define cs35l41_mdsync_up(m) (-EIO)
static int unexpected_update(void) { assert(0); return -EIO; }
#define regmap_update_bits(...) unexpected_update()
#define regmap_read(m,r,v) read_reg(r,v)
#define regmap_write(m,r,v) write_reg(r,v)
static int read_reg(unsigned reg, unsigned *out) {
    unsigned base = reads % 2 ? CS35L41_IRQ1_MASK1 : CS35L41_IRQ1_STATUS1;
    assert(active && reads < 8 && reg == base + 4 * (reads / 2));
    *out = !reads ? fault : reads == 1 ? mask : 0;
    if (++reads == fail) {
        *out = ~0U; /* Never treat data left by a failed transfer as valid. */
        return -EIO;
    }
    return 0;
}
static int write_reg(unsigned reg, unsigned value) {
    if (reg == CS35L41_IRQ1_MASK1) {
        assert(!active || value == ~0U);
        mask = value;
        return 0;
    }
    assert(mask == ~0U);
    assert(active && reads == 8 && reg == CS35L41_IRQ1_STATUS1);
    assert(value == (fault & ~(CS35L41_PDN_DONE_MASK | CS35L41_PUP_DONE_MASK)));
    writes++;
    return fail == 9 ? -EIO : 0;
}
"""

exercise = r"""
int main(void) {
    struct cs35l41_private chip = {0};
    for (int fixed = 0; fixed < 2; fixed++) {
        chip.dsp.fixed_firmware = fixed;
        for (fail = 0; fail <= 10; fail++) {
            fault = CS35L41_TEMP_ERR | CS35L41_PDN_DONE_MASK;
            chip.pdx_blocked = false;
            assert(!cs35l41_set_irq_masks(&chip));
            reads = writes = puts_pm = releases = errors = 0;
            int rc = cs35l41_irq(1, &chip);
            assert(rc == (fail < 9 ? IRQ_NONE : IRQ_HANDLED));
            assert(!active && puts_pm == !!fail && reads == (fail < 9 ? fail : 8));
            assert(chip.pdx_blocked == fixed);
            assert(writes == (fixed && fail >= 9));
            assert(releases == (!fixed && fail >= 9));
            assert(errors == (fail < 9 || (fixed && fail == 9)));
        }
    }
    /* Use the independent HDA bit definitions and the measured handset mask.
     * Power transition completions belong to the polling path, never the IRQ. */
    const unsigned sources[] = {CS35L41_BST_OVP_ERR_MASK, CS35L41_BST_DCM_UVP_ERR_MASK,
        CS35L41_BST_SHORT_ERR_MASK, CS35L41_TEMP_WARN_MASK, CS35L41_TEMP_ERR_MASK,
        CS35L41_AMP_SHORT_ERR_MASK};
    for (unsigned subset = 0; subset < BIT(ARRAY_SIZE(sources)); subset++) {
        unsigned bits = 0;
        for (unsigned i = 0; i < ARRAY_SIZE(sources); i++)
            if (subset & BIT(i)) bits |= sources[i];
        for (unsigned completion = 0; completion < 4; completion++) {
            fault = bits | (completion & 1 ? CS35L41_PUP_DONE_MASK : 0)
                         | (completion & 2 ? CS35L41_PDN_DONE_MASK : 0);
            chip.pdx_blocked = false;
            unsigned delay = 100;
            chip.pdx_urgent = &delay;
            mask = ~0U;
            reads = writes = puts_pm = releases = errors = 0;
            assert(cs35l41_irq(1, &chip) == IRQ_NONE && !chip.pdx_blocked && !writes);
            assert(!cs35l41_set_irq_masks(&chip) && mask == 0x7ffd7e3fU);
            reads = 0;
            assert(cs35l41_irq(1, &chip) == (bits ? IRQ_HANDLED : IRQ_NONE));
            assert(chip.pdx_blocked == !!bits && writes == !!bits);
            if (bits) {
                assert(mask == ~0U && !delay);
                assert(!cs35l41_set_irq_masks(&chip) && mask == ~0U);
            }
            reads = 0; /* Assert the same physical fault again. */
            assert(cs35l41_irq(1, &chip) == IRQ_NONE && chip.pdx_blocked == !!bits);
            assert(writes == !!bits && !releases && !errors && puts_pm == 3 && !active);
        }
    }
    puts("CS35L41 shared IRQ: PM, eight read failures, ack and 256 fault/completion cases OK");
}
"""

with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp)
    directory = tree / "sound/soc/codecs"
    directory.mkdir(parents=True)
    for name in ("cs35l41.c", "cs35l41.h", "cs35l41-lib.c"):
        shutil.copyfile(src / "sound/soc/codecs" / name, directory / name)
    subprocess.run(["git", "apply", patch], cwd=tree, check=True)
    code = (directory / "cs35l41.c").read_text()
    probe = code[code.index("int cs35l41_probe("):code.index("EXPORT_SYMBOL_GPL(cs35l41_probe)")]
    remove = code[code.index("void cs35l41_remove("):code.index("EXPORT_SYMBOL_GPL(cs35l41_remove)")]
    assert (probe.index("cs35l41_dsp_init(") < probe.index("pm_runtime_enable(")
            < probe.index("devm_request_threaded_irq(") < probe.index("snd_soc_register_component("))
    for path in (probe, remove):
        assert path.index("devm_free_irq(") < path.index("pm_runtime_disable(")
    handler = code[code.index("#define CS35L41_PDX_FAULTS"):
                   code.index("static const struct reg_sequence cs35l41_pup_patch")]
    header = (src / "include/sound/cs35l41.h").read_text()
    start = code.index("static int cs35l41_set_irq_masks(")
    handler += code[start:code.index("\n}", start) + 2]
    macros = [line for line in header.splitlines() if line.startswith("#define CS35L41_")
              and (line.split()[1] in handler + stub + exercise
                   or line.split()[1].removesuffix("_SHIFT") + "_MASK" in exercise)]
    binary = tree / "irq"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Werror",
                    "-x", "c", "-", "-o", binary],
                   input="\n".join([*macros, stub, handler, exercise]), text=True, check=True)
    subprocess.run([binary], check=True)
